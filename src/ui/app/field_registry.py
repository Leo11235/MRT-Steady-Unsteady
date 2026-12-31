"""
One entry per input field: what to call it, what unit it carries, what to
explain about it.

WHY THIS EXISTS
---------------
The old UI described the same field in six different places — a label dict on
the steady page, another on the unsteady page, a help dict beside each, a
unit-category map in display.py, and a pretty-name map in results_units.py.
Adding a field meant six edits, and they drifted.  Worse, results pages and
input forms disagreed about what things were called.

This module is the single answer to "what is this key?".  The input forms build
themselves from it, and the results pages read the same entries, so a value
shown on a results page carries the same label and unit it had on the form.

WHAT LIVES HERE VS. IN THE SCHEMA
---------------------------------
The backend's input_schema.jsonc decides WHICH fields exist and WHEN they're
required — per CV, per physics model, and which pairs are alternates.  That
stays the backend's business, because the physics decides it.

This registry decides HOW each field is presented.  It carries no notion of
"required", no grouping, and no model logic.  Anything the schema can answer,
ask the schema.

The two must agree on key names, which `check_registry_covers_schema()` at the
bottom asserts.  It's exposed for the test suite to call, so a field added to a
schema without a label fails a test rather than showing up as a blank row.

UNITS
-----
`category` names a category in src/common/variable_conversions.py, which is
where the unit dropdown's options come from.  Fields whose category is
"dimensionless" get no dropdown.

A blank form starts every field in the user's chosen unit system, from the
"Default output units" setting: SI, MRT or IMP.  Nothing is hardcoded per
field, so switching that setting moves the whole form together rather than
leaving a scattering of exceptions behind.

DEFAULT VALUES
--------------
Pre-filled values live in src/common/static_data/default_inputs.jsonc, not
here.  They're physical properties and empirical constants, so they belong
beside the unit tables where the backend can read them too, and where they can
be documented with their sources.
"""

from __future__ import annotations

import functools
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from src.common import default_inputs
from src.common import variable_conversions as vc


# =============================================================================
# The entry
# =============================================================================

@dataclass(frozen=True)
class FieldSpec:
    """How one config key is presented to the user.

    key         The name used in the config file and by the backend.
    label       What the form and results pages call it.
    category    A category from variable_conversions ("length", "pressure",
                "dimensionless", ...).  Drives the unit dropdown.
    help        Tooltip text.  Say what it means and give a typical value;
                this is the only in-app documentation these inputs get.
    value_type  "float", "int" or "text".  Controls coercion and validation.
    choices     For "text" fields with a fixed set of valid answers; renders
                as a dropdown instead of a free-text entry.
    """
    key: str
    label: str
    category: str
    help: str
    value_type: str = "float"
    choices: tuple[str, ...] = ()

    def unit_for(self, system: str = "SI") -> str:
        """The unit a blank form shows, in the user's chosen unit system."""
        try:
            return vc.unit_for_system(self.category, system)
        except (ValueError, KeyError):
            return vc.SI_UNITS[self.category]

    @property
    def unit(self) -> str:
        """SI unit for this field.  Prefer unit_for() where the system matters."""
        return vc.SI_UNITS[self.category]

    @property
    def default(self) -> Any:
        """Pre-filled value as a [value, unit] pair, or None for a blank field.

        Read from default_inputs.jsonc rather than stored here, so the values
        stay data and can carry their own documentation. v1.6.14: an optional
        unsteady input starts on the default the backend schema gives it (the
        rail, the launch-day air, the nozzle losses), so the form shows what a
        blank would have used.
        """
        found = default_inputs.default_for(self.key)
        return found if found is not None else _schema_optional_defaults().get(self.key)

    @property
    def unit_options(self) -> list[str]:
        """Every unit the dropdown offers.  Empty for dimensionless and text
        fields, which means "render no dropdown"."""
        if self.category == "dimensionless" or self.value_type == "text":
            return []
        return vc.units_in_category(self.category)

    @property
    def is_numeric(self) -> bool:
        return self.value_type in ("float", "int")


DIMENSIONLESS = "dimensionless"

# The regression coefficient's units depend on the regression exponent, so it gets its
# own category and its own converter. See REGRESSION COEFFICIENT in variable_conversions.
REGRESSION = vc.REGRESSION_COEFFICIENT

# The 'a' tooltip is long because a's units are the least obvious thing in either form,
# and this is the only documentation these inputs get in-app. Shared by steady and
# unsteady, which spell the key differently but mean the same quantity.
_REGRESSION_HELP = (
    "The 'a' in r_dot = a*G_ox^n. Paraffin with N2O is about 0.132 in the default convention.\n\n"
    "UNITS: 'a' has no fixed unit, instead absorbing whatever is left after dividing a speed by a flux raised to n. For n = 0.555, 'a' has units [m^2.11 kg^-0.555 s^-0.445]. Conventionally, 'a' has a rate unit paired with a flux unit, resulting in '(mm/s)/(kg/m^2*s)^n.'\n\n"
    "IMPORTANT: Changing the regression exponent 'n' does not change the number in this box, but it does change what that number means, so copy a and n from your research together. The default was also fitted against OXIDIZER flux, not total flux; a value fitted against total flux will not transfer even with the correct units."
)



# =============================================================================
# Steady fields
# =============================================================================

_STEADY: tuple[FieldSpec, ...] = (
    FieldSpec("oxidizer_mass_flow_rate", "Oxidizer mass flow rate", "mass_flow",
              "Steady-state N2O mass flow rate through the injector."),
    FieldSpec("chamber_pressure", "Chamber pressure", "pressure",
              "Combustion-chamber stagnation pressure."),
    FieldSpec("fuel_external_diameter", "Fuel external diameter", "length",
              "Outer diameter of the fuel grain, bounded by the case."),
    FieldSpec("fuel_length", "Fuel length", "length",
              "Length of the fuel grain."),
    FieldSpec("fuel_grain_density", "Fuel grain density", "density",
              "Bulk density of the solid fuel."),
    FieldSpec("regression_rate_scaling_coefficient", "Regression coefficient (a)", REGRESSION,
              _REGRESSION_HELP),
    FieldSpec("regression_rate_exponent", "Regression exponent (n)", DIMENSIONLESS,
              "The 'n' in r_dot = a*G^n. Paraffin with N2O is around 0.555. See regression coefficient description above if you are considering changing this value. "),
    FieldSpec("liquid_oxidizer_type", "Liquid oxidizer", DIMENSIONLESS,
              "Oxidizer species, looked up in the PROPEP tables.",
              value_type="text", choices=("NITROUS OXIDE",)),
    FieldSpec("solid_fuel_type", "Solid fuel", DIMENSIONLESS,
              "Fuel species, looked up in the PROPEP tables.",
              value_type="text", choices=("EICOSANE (PARAFFIN)",)),

    # kinematics
    FieldSpec("target_apogee", "Target apogee", "distance",
              "Design apogee, measured ABOVE THE LAUNCH PAD. The convergence solver "
              "iterates fuel mass until the trajectory reaches this height above the site."),
    FieldSpec("launch_site_altitude", "Launch site altitude", "distance",
              "Launch-site elevation above sea level."),
    FieldSpec("dry_mass", "Dry mass", "mass",
              "The mass of the rocket without any propellant."),
    FieldSpec("rocket_external_diameter", "Rocket external diameter", "length",
              "Airframe outer diameter."),
    FieldSpec("drag_coefficient", "Drag coefficient", DIMENSIONLESS,
              "Rocket drag coefficient. Slender rockets sit around 0.5 to 0.7."),
    FieldSpec("launch_angle", "Launch angle", "angle",
              "Launch rail angle from vertical. 0 degrees is straight up."),

    # hotfire alternates: fill exactly one
    FieldSpec("fuel_mass", "Fuel mass", "mass",
              "Total solid fuel loaded."),
    FieldSpec("initial_internal_fuel_diameter", "Initial internal fuel diameter", "length",
              "Initial fuel port diameter."),
)


# =============================================================================
# Unsteady fields
# =============================================================================

_UNSTEADY: tuple[FieldSpec, ...] = (
    # ---- CV1 tank ----
    FieldSpec("tank_internal_diameter", "Internal diameter", "length",
              "Inner diameter of the oxidizer tank shell."),
    FieldSpec("tank_temperature", "Initial temperature", "temperature",
              "Initial N2O bulk temperature."),
    FieldSpec("tank_oxidizer_mass", "Oxidizer mass", "mass",
              "Total oxidizer mass."),
    FieldSpec("tank_ullage_factor", "Ullage factor", DIMENSIONLESS,
              "Vapor volume over liquid volume at t=0. 0.10 means the tank is one eleventh vapor."),
    # v1.6.14: backend only (UI_HIDDEN_FIELDS); kept so results and old presets still have a label for it
    FieldSpec("tank_ullage_volume_fraction", "Ullage volume fraction (V_v/V_T)", DIMENSIONLESS,
              "Share of the tank's volume that is vapor at t=0, from 0 to below 1."),
    FieldSpec("tank_internal_length", "Internal length", "length",
              "Full internal length, including end caps."),

    # ---- CV2 valve ----
    FieldSpec("valve_time_constant", "Time constant", "time",
              "How long the valve takes to fully open."),
    FieldSpec("sigmoid_half_time", "Sigmoid half-time", "time",
              "Time at which the sigmoid valve reaches 50 percent open."),
    FieldSpec("sigmoid_steepness", "Sigmoid steepness", DIMENSIONLESS,
              "Sharpness of the sigmoid. Higher values approach a step."),

    # ---- CV3 injector ----
    FieldSpec("injector_discharge_coefficient", "Discharge coefficient", DIMENSIONLESS,
              "Injector discharge coefficient. (Usually 0.6 to 0.85.)"),
    FieldSpec("injector_number_of_holes", "Number of holes", DIMENSIONLESS,
              "Total number of orifices in the injector plate.",
              value_type="int"),
    FieldSpec("injector_hole_diameter", "Hole diameter", "length",
              "Diameter of one injector hole."),
    FieldSpec("feed_pressure_loss", "Feed pressure loss", "pressure",
              "Constant static pressure lost upstream of the injector, across the feed lines and valve."),
    FieldSpec("feed_pressure_loss_fraction", "Feed pressure loss fraction", DIMENSIONLESS,
              "Share of the tank-to-chamber pressure drop lost in the feed lines and valve, from 0 to below 1. May beat a constant feed pressure loss, which understates the mass flow through a feed late into the burn. (MRT hotfires usually around 0.21 to 0.34.)"),

    # ---- CV5 nozzle (optional, v1.6.5) ----
    FieldSpec("nozzle_divergence_half_angle", "Divergence half-angle", "angle",
              "Half-angle of the conical diverging section; sets the divergence loss (1 + cos a)/2. "),
    FieldSpec("nozzle_divergence_length", "Divergence length", "length",
              "Axial length of the diverging section, throat to exit; the half-angle is worked out from it. "),
    FieldSpec("nozzle_efficiency", "Nozzle efficiency", DIMENSIONLESS,
              "Thrust multiplier for nozzle losses other than divergence: friction, heat transfer, two-phase flow. Usually 0.95 to 0.99."),

    # ---- CV4 chamber ----
    FieldSpec("chamber_fuel_length", "Fuel length", "length",
              "Length of the fuel grain."),
    FieldSpec("chamber_fuel_density", "Fuel density", "density",
              "Bulk density of the solid fuel."),
    FieldSpec("chamber_fuel_external_diameter", "Fuel external diameter", "length",
              "Outer diameter of the fuel grain, bounded by the case."),
    FieldSpec("chamber_regression_rate_scaling_constant", "Regression coefficient (a)", REGRESSION,
              _REGRESSION_HELP),
    FieldSpec("chamber_regression_rate_exponent", "Regression exponent (n)", DIMENSIONLESS,
              "The 'n' in r_dot = a*G^n. Paraffin with N2O is around 0.555."),
    FieldSpec("chamber_cstar_efficiency", "C* efficiency", DIMENSIONLESS,
              "Fraction of the theoretical characteristic velocity (c*) that the chamber actually delivers, from 0 to 1. 1.0 assumes perfect combustion. Paraffin/N2O hybrids typically run 0.85 to 0.95. Lowering it drops chamber pressure, thrust and Isp by roughly the same fraction."),
    FieldSpec("pre_chamber_diameter", "Pre-chamber diameter", "length",
              "Diameter of the empty volume upstream of the fuel grain."),
    FieldSpec("pre_chamber_length", "Pre-chamber length", "length",
              "Length of the empty volume upstream of the fuel grain. With the "
              "diameter this sets the pre-chamber volume."),
    FieldSpec("post_chamber_diameter", "Post-chamber diameter", "length",
              "Diameter of the empty volume between the grain and the throat."),
    FieldSpec("post_chamber_length", "Post-chamber length", "length",
              "Length of the empty volume between the grain and the throat."),
    FieldSpec("chamber_fuel_mass", "Fuel mass", "mass",
              "Total solid fuel loaded."),
    FieldSpec("chamber_fuel_internal_diameter", "Fuel internal diameter", "length",
              "Initial fuel port diameter."),

    # ---- CV5 nozzle ----
    FieldSpec("nozzle_throat_diameter", "Throat diameter", "length",
              "Nozzle throat diameter. Sets the chamber pressure for a given mass flow."),
    FieldSpec("nozzle_exit_diameter", "Exit diameter", "length",
              "Nozzle exit-plane diameter. Together with the throat this sets the expansion ratio, and so the altitude the nozzle best suits."),

    # ---- CV6 trajectory ----
    FieldSpec("rocket_dry_mass", "Dry mass", "mass",
              "The mass of the rocket without any propellant."),
    FieldSpec("rocket_drag_coefficient", "Drag coefficient (low speed)", DIMENSIONLESS,
              "Rocket drag coefficient at low speed, such as OpenRocket's value near Mach 0.3."),
    FieldSpec("rocket_outer_diameter", "Outer diameter", "length",
              "Rocket maximum outer diameter."),
    FieldSpec("rocket_launch_angle", "Launch angle", "angle",
              "Launch rail angle from vertical. 0 degrees is straight up."),
    FieldSpec("drogue_parachute_drag_coefficient", "Drogue drag coefficient", DIMENSIONLESS,
              "Drogue parachute drag coefficient."),
    FieldSpec("drogue_parachute_diameter", "Drogue diameter", "length",
              "Drogue parachute canopy diameter."),
    FieldSpec("main_parachute_deployment_altitude_agl", "Main deploy altitude AGL", "distance",
              "Altitude above ground at which the main parachute deploys."),
    FieldSpec("main_parachute_drag_coefficient", "Main drag coefficient", DIMENSIONLESS,
              "Main parachute drag coefficient."),
    FieldSpec("main_parachute_diameter", "Main diameter", "length",
              "Main parachute canopy diameter."),
    FieldSpec("launch_site_altitude_asl", "Launch site altitude ASL", "distance",
              "Launch-site (or test-site) elevation above sea level."),
    # v1.6.6: optional, apart from the drag curve, which is the alternative to the drag coefficient
    FieldSpec("rail_length", "Rail length", "distance",
              "Length of the launch rail."),
    FieldSpec("rail_button_height", "Rail button height", "distance",
              "Height of the upper rail button above the nozzle exit. The rocket leaves the rail when the button passes the top, so it travels the rail length minus this."),
    FieldSpec("launch_air_temperature", "Launch-day air temperature", "temperature",
              "Air temperature at the site on the day. Shifts the standard-atmosphere profile; warmer air is thinner, so the rocket flies higher."),
    # v1.6.14: the dropdown beside the drag coefficient (widgets/drag_curve_picker.py); the value is the curve itself
    FieldSpec("rocket_drag_curve", "Drag curve", DIMENSIONLESS,
              "Optional, instead of the number on the left. Pick a curve you imported before, or import a CSV of "
              "drag coefficient against Mach number. That can be an OpenRocket simulation export with Mach number "
              "and Drag coefficient ticked (tick Thrust too for separate motor-on and motor-off drag), or a table "
              "with columns Mach, Cd. The curve is saved in the preset. Drag force uses the area from 'Outer "
              "diameter', so make sure it matches OpenRocket's reference diameter (by default its largest body "
              "diameter), or the drag will be off by the ratio of the two areas.",
              value_type="curve"),
)


# =============================================================================
# Physics model presentation
# =============================================================================
#
# Which models exist per CV comes from the schema.  These two say how to show
# them: a display name, and a paragraph explaining what the model assumes.

# v1.6.7: the overall physics model (a simulation setting), wire name -> what the Sim settings tab shows
PHYSICS_MODEL_LABELS: dict[str, str] = {
    "two_phase_equilibrium": "Two-phase equilibrium",
    "polytropic_incompressible": "Polytropic incompressible",
    "custom": "Custom",
}

PHYSICS_MODEL_DESCRIPTIONS: dict[str, str] = {
    "two_phase_equilibrium":
        "A saturated-equilibrium tank, smoothstep valve, NHNE/HEM injector, a 0D chamber with a c* efficiency, a frozen nozzle with divergence loss and an efficiency factor, and a 2-DOF flight off a launch rail, with Mach-dependent drag in the launch-day atmosphere. Main difference from the polytropic incompressible model is that the tank stays in equilibrium and the injector handles N2O boiling as it flows.",
    "polytropic_incompressible":
        "Jean-Philyppe's 2023 model: a polytropic vapour tank, instant valve, SPI injector with a constant feed loss, ideal combustion and an ideal nozzle, and 1-D flight with a constant drag coefficient in the standard atmosphere, at the dry mass once the engine is off.",
    "custom":
        "Each control volume uses the model chosen on its own tab.",
}


def physics_model_label(wire: str) -> str:
    return PHYSICS_MODEL_LABELS.get(wire, wire)


def physics_model_wire(label: str) -> str:
    return next((wire for wire, shown in PHYSICS_MODEL_LABELS.items() if shown == label), label)


def physics_model_description(wire: str) -> str:
    return PHYSICS_MODEL_DESCRIPTIONS.get(wire, "")


MODEL_LABELS: dict[str, str] = {
    "static_fire":                 "Static fire",
    "saturated_equilibrium":       "Saturated equilibrium",
    "joel_polytropic":             "Polytropic vapour (Joel)",
    "smoothstep":                  "Smoothstep",
    "linear":                      "Linear",
    "sigmoid":                     "Sigmoid",
    "instant":                     "Instant",
    "SPI":                         "SPI",
    "NHNE":                        "NHNE / HEM",
    "0D_quasi_steady":             "0D quasi-steady",
    "1D_frozen":                   "1D frozen",
    "2dof":                        "2-DOF",
    "joel_1dof":                   "1-DOF",
}

# v1.6.14: in the backend, not the form. The ullage volume fraction says what the ullage factor says, and the linear
# and sigmoid valves stay for configs that use them. A loaded preset that uses a hidden model still shows it.
UI_HIDDEN_FIELDS = frozenset({"tank_ullage_volume_fraction"})
UI_HIDDEN_MODELS = frozenset({"linear", "sigmoid"})

MODEL_DESCRIPTIONS: dict[str, str] = {
    "saturated_equilibrium":
        "Liquid and vapour N2O in phase equilibrium inside adiabatic walls; the tank pressure follows the saturation curve. The outlet draws liquid, then a blend of liquid and two-phase mixture as the level reaches it, then mixture alone.",
    "joel_polytropic":
        "Joel's tank. While there is liquid it is the same saturated equilibrium, with the outlet drawing liquid alone. Once the liquid is gone, the vapour expands along a polytropic process, with the compressibility factor and exponent frozen at that moment.",
    "smoothstep":
        "The valve opens along a smooth S-curve, from closed at t=0 to fully open at t=(time constant).",
    "linear":
        "The valve opens linearly from closed to fully open over the time constant.",
    "sigmoid":
        "The valve opens along a logistic curve centred on the half-time. Steepness controls how sharp the transition is, with high values approaching a step.",
    "instant":
        "The valve is fully open from t=0, with no opening transient.",
    "SPI":
        "Single-phase incompressible flow. Each stream the outlet feeds (liquid, then two-phase mixture) flows through the orifices as an incompressible fluid at its own density. It ignores flashing in the orifice, so it overpredicts the flow of a saturated liquid.",
    "NHNE":
        "Two-phase injector flow. The liquid follows Dyer's non-homogeneous non-equilibrium model, which sits between the incompressible limit and the homogeneous equilibrium limit (which chokes). The two-phase mixture drawn late in the burn flows as a homogeneous equilibrium fluid. The discharge coefficient then covers only the orifice's own losses.",
    "0D_quasi_steady":
        "The chamber as one well-mixed volume at chemical equilibrium. Combustion properties come from CEA at the current pressure and O/F, scaled by the c* efficiency, and the fuel port regresses as r_dot = a*G_ox^n. The pre- and post-chamber volumes store gas and damp pressure transients. Once the fuel is gone, the tank's leftover oxidizer purges through the chamber and nozzle.",
    "1D_frozen":
        "One-dimensional isentropic expansion with the gas composition frozen at the chamber's, so the exhaust does not recombine on its way out. Handles under-expanded, ideal and over-expanded flow, including flow separation in a heavily over-expanded nozzle. The divergence loss and nozzle efficiency (locked, under Advanced) scale the thrust.",
    "2dof":
        "Two-degree-of-freedom point mass, vertical and downrange. The rocket starts on the launch rail; once off it, the thrust follows the velocity, so gravity bends the path over (a gravity turn). Drag is the low-speed drag coefficient scaled with Mach number by a generic curve, or an imported drag curve, in the launch-day atmosphere, and gravity weakens with altitude. The drogue opens at apogee, the main at its set altitude.",
    "joel_1dof":
        "Joel's flight. The rocket moves along a straight line at the launch angle until apogee, then falls straight down under its parachutes, still feeling its own drag, at the dry mass once the engine is off. Constant drag coefficient, standard atmosphere, gravity weakening with altitude. The rail length only sets where the rail departure speed is read.",
    "static_fire":
        "The rocket is held at the test site, as on a test stand: the engine runs in the site's ambient air, and the run ends when it stops. No trajectory.",
}


def model_label(wire: str) -> str:
    """Display name for a model, falling back to the wire name."""
    return MODEL_LABELS.get(wire, wire)


def model_wire(label: str) -> str:
    """Reverse of model_label."""
    for wire, shown in MODEL_LABELS.items():
        if shown == label:
            return wire
    return label


def model_description(wire: str) -> str:
    return MODEL_DESCRIPTIONS.get(wire, "")


# =============================================================================
# Lookup
# =============================================================================

FIELDS: dict[str, FieldSpec] = {spec.key: spec for spec in (_STEADY + _UNSTEADY)}

# Keys unique to each simulator, for the rare caller that needs to know.
STEADY_KEYS: tuple[str, ...] = tuple(spec.key for spec in _STEADY)
UNSTEADY_KEYS: tuple[str, ...] = tuple(spec.key for spec in _UNSTEADY)


def get(key: str) -> FieldSpec:
    """The spec for a key.  Raises KeyError for an unregistered one, which is
    always a bug rather than a user-input problem."""
    if key not in FIELDS:
        raise KeyError(
            f"No field registry entry for {key!r}. Add one to field_registry.py "
            f"so the form and the results pages agree about what it is."
        )
    return FIELDS[key]


def label(key: str) -> str:
    """Display label, falling back to the raw key so an unregistered field
    still renders something rather than crashing a whole page."""
    spec = FIELDS.get(key)
    return spec.label if spec else key


def help_text(key: str) -> str:
    spec = FIELDS.get(key)
    return spec.help if spec else ""


def category(key: str) -> Optional[str]:
    spec = FIELDS.get(key)
    return spec.category if spec else None


def has(key: str) -> bool:
    return key in FIELDS


# =============================================================================
# Consistency with the backend schemas
# =============================================================================

_ROOT = Path(__file__).resolve().parents[3]
_UNSTEADY_SCHEMA = _ROOT / "src" / "backend" / "unsteady" / "static_data" / "input_schema.jsonc"
_STEADY_SCHEMA = _ROOT / "src" / "backend" / "steady" / "static_data" / "input_schema.jsonc"


def _read_jsonc(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    text = re.sub(r"//.*?$", "", text, flags=re.MULTILINE)
    # Trailing commas are legal in .jsonc and turn up whenever someone comments
    # out the last entry in a block. Strip them rather than failing to parse.
    text = re.sub(r",(\s*[}\]])", r"\1", text)
    return json.loads(text)


def _flatten(items) -> list[str]:
    """Schema lists nest one level: a list is an alternate-field group, a dict (v1.6.5) an optional group."""
    out: list[str] = []
    for item in items:
        out.extend(item) if isinstance(item, (list, dict)) else out.append(item)
    return out


def unsteady_schema_keys() -> dict[tuple[str, str], list[str]]:
    """{(cv, model): [field keys]} straight from the backend schema.

    This is what the unsteady form iterates to decide which fields to show for
    the currently selected model."""
    schema = _read_jsonc(_UNSTEADY_SCHEMA)
    return {(cv, model): _flatten(keys)
            for cv, models in schema.items()
            for model, keys in models.items()}


def unsteady_schema_optional() -> dict[tuple[str, str], list[dict]]:
    """{(cv, model): [optional groups]}, each group {key: default or None}: fill at most one key, and a blank
    group takes its defaults (v1.6.5)."""
    schema = _read_jsonc(_UNSTEADY_SCHEMA)
    return {(cv, model): [entry for entry in keys if isinstance(entry, dict)]
            for cv, models in schema.items() for model, keys in models.items()}


@functools.lru_cache(maxsize=1)
def _schema_optional_defaults() -> dict:
    """{key: default pair} for every optional unsteady input whose schema group names a default (v1.6.14)"""
    found: dict = {}
    for groups in unsteady_schema_optional().values():
        for group in groups:
            for key, value in group.items():
                if value is not None:
                    found.setdefault(key, value)
    return found


def unsteady_schema_alternates() -> dict[str, list[tuple[str, ...]]]:
    """{cv: [groups]}: the alternate-field groups (fill exactly one) the backend schema lists for each CV, from
    whichever of the CV's models names them.  v1.6.4: replaces a hand-kept copy in backend_bridge."""
    schema = _read_jsonc(_UNSTEADY_SCHEMA)
    groups: dict[str, list[tuple[str, ...]]] = {}
    for cv, models in schema.items():
        for keys in models.values():
            for entry in keys:
                if isinstance(entry, list) and tuple(entry) not in groups.setdefault(cv, []):
                    groups[cv].append(tuple(entry))
    return {cv: g for cv, g in groups.items() if g}


def steady_schema_keys() -> dict[str, list[str]]:
    """{group: [field keys]} from the backend schema.

    NOTE: the steady schema names PHYSICS keys (fuel_external_radius) because
    steady validates after the diameter-to-radius conversion, whereas the
    unsteady schema names USER keys (tank_internal_diameter) because it
    validates before.  We translate here so callers see user keys either way.
    """
    schema = _read_jsonc(_STEADY_SCHEMA)
    return {group: [_radius_to_diameter(k) for k in _flatten(keys)]
            for group, keys in schema.items()}


def _radius_to_diameter(key: str) -> str:
    """Mirror of the backend loaders' diameter-to-radius rename, run backwards.

    Only used to reconcile the steady schema with this registry; the UI itself
    always writes diameters."""
    return key.replace("radius", "diameter") if "radius" in key else key


def check_registry_covers_schema() -> list[str]:
    """Every key either schema names must have a registry entry.

    Returns a list of problems, empty when consistent.  Also checks that every
    declared unit category and default unit actually exists in
    variable_conversions, since a bad one there would only surface when the
    form tried to render that field's dropdown.
    """
    problems: list[str] = []

    for (cv, model), keys in unsteady_schema_keys().items():
        for key in keys:
            if key not in FIELDS:
                problems.append(f"unsteady {cv}/{model}: {key!r} has no registry entry")

    for group, keys in steady_schema_keys().items():
        for key in keys:
            if key not in FIELDS:
                problems.append(f"steady {group}: {key!r} has no registry entry")

    # Every category must exist in variable_conversions, and must resolve to a
    # real unit in all three systems, otherwise the dropdown blows up at render
    # time in whichever system the user happens to have selected.
    for spec in FIELDS.values():
        if spec.category not in vc.CATEGORIES:
            problems.append(f"{spec.key!r}: unknown unit category {spec.category!r}")
            continue
        for system in vc.UNIT_SYSTEMS:
            unit = spec.unit_for(system)
            if unit not in vc.units_in_category(spec.category):
                problems.append(
                    f"{spec.key!r}: {system} resolves to {unit!r}, which isn't "
                    f"a {spec.category} unit")

    # A default must be a pair whose unit matches the field's category, or a
    # string for a text field. A mismatch would load a wrong number silently.
    for spec in FIELDS.values():
        default = spec.default
        if default is None:
            continue
        if spec.value_type == "text":
            if not isinstance(default, str):
                problems.append(f"{spec.key!r}: text field has a non-string default")
        elif not (isinstance(default, (list, tuple)) and len(default) == 2):
            problems.append(f"{spec.key!r}: default should be a [value, unit] pair")
        elif not vc.is_known_unit(default[1]):
            problems.append(f"{spec.key!r}: default unit {default[1]!r} is unknown")
        elif spec.unit_options and default[1] not in spec.unit_options:
            # v1.6.14: the field has to offer the default's unit (a "distance" field offers m, which is filed as a length)
            problems.append(
                f"{spec.key!r}: default unit {default[1]!r} is not one of "
                f"the {spec.category} units the field offers")

    return problems
