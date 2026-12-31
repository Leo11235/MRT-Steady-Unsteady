"""
Unsteady input form.

Seven tabs: simulation settings, then one per control volume.

    Sim settings   name, description, overall physics model, warnings and graph output
    Tank           CV1      Injector   CV3      Nozzle       CV5
    Valve          CV2      Chamber    CV4      Rocket body  CV6

Each control-volume tab opens with its physics-model dropdown and a paragraph
explaining what that model assumes, then the inputs that model needs. Changing
the model swaps the fields underneath without discarding what's typed in the
ones it hides.

The whole form is generated from the backend schema: every CV, every model and
every field. The field registry supplies labels, units and help text. Adding a
model to the schema makes it appear here with its own fields, and nothing in
this file changes.

The old version kept a hand-maintained `_MODEL_FIELDS` map and a
`_DEFAULT_CV_INPUTS` dict that both had to track the schema by hand.
"""

from __future__ import annotations

import customtkinter as ctk

from src.common import variable_conversions as vc
from src.ui.app import backend_bridge, theme
from src.ui.app import field_registry as registry
from src.ui.app.pages.input_page import InputPage, VALUE_INDENT
from src.ui.app.widgets.drag_curve_picker import DragCoefficientField, DragCurvePicker
from src.ui.app.widgets.error_popup import show_error_list
from src.ui.app.widgets.tooltip import Tooltip


# Tab label per control volume, in tab order.
CV_TABS: dict[str, str] = {
    "CV1_tank":       "Tank",
    "CV2_valve":      "Valve",
    "CV3_injector":   "Injector",
    "CV4_chamber":    "Chamber",
    "CV5_nozzle":     "Nozzle",
    "CV6_trajectory": "Rocket body",
}

# Inputs with defensible defaults, locked behind a padlock under their own header. v1.6.14: the nozzle losses too.
_ADVANCED: dict[str, tuple[str, tuple[str, ...]]] = {
    "CV4_chamber": ("Advanced (propellant & combustion parameters)", (
        "chamber_fuel_density",
        "chamber_regression_rate_scaling_constant",
        "chamber_regression_rate_exponent",
        "chamber_cstar_efficiency",
    )),
    # v1.6.17: the efficiency first, then the half-angle/length pair under its note
    "CV5_nozzle": ("Advanced (nozzle losses)", (
        "nozzle_efficiency",
        "nozzle_divergence_half_angle",
        "nozzle_divergence_length",
    )),
}
# v1.6.17: the physics model a new form starts on
_DEFAULT_PHYSICS = "two_phase_equilibrium"
_DRAG = "rocket_drag_coefficient"
_CURVE = "rocket_drag_curve"

ALTERNATES = backend_bridge.UNSTEADY_ALTERNATES


class UnsteadyPage(InputPage):
    TITLE = "Unsteady simulation"
    KIND = "unsteady"

    # ==================================================================
    # Tabs
    # ==================================================================

    def _build_tabs(self) -> None:
        self._schema = registry.unsteady_schema_keys()
        self._models: dict[str, list[str]] = {}
        for cv, model in self._schema:
            self._models.setdefault(cv, []).append(model)

        self.sim_name_var = ctk.StringVar()
        self.warnings_var = ctk.BooleanVar(value=True)
        # Off by default: rendering every graph adds ~30 s to a run, so it
        # is opt-in rather than something you have to remember to switch off.
        self.save_pdf_var = ctk.BooleanVar(value=False)
        self.save_png_var = ctk.BooleanVar(value=False)

        self.model_vars: dict[str, ctk.StringVar] = {}
        self._model_desc: dict[str, ctk.CTkLabel] = {}
        self._pickers: dict[str, ctk.CTkOptionMenu] = {}
        # v1.6.7: each group note with the keys it governs, so it hides with them when the model changes
        self._group_notes: dict[str, list] = {}
        # v1.6.7: the overall physics model; new forms start on _DEFAULT_PHYSICS. Other settings a loaded config
        # overrides are kept and written back, where they used to be dropped on save.
        self.physics_model_var = ctk.StringVar(value=registry.physics_model_label(_DEFAULT_PHYSICS))
        # v1.6.14: the physics model whose defaults the form shows (Joel's ideal c* and nozzle differ)
        self._defaults_wire = _DEFAULT_PHYSICS
        self._settings_override: dict = {}

        self._build_sim_tab(self.add_tab("Sim settings"))
        for cv, tab_name in CV_TABS.items():
            if cv in self._models:
                self._build_cv_tab(self.add_tab(tab_name), cv)

    def _after_build(self) -> None:
        # Hide the fields the default model doesn't use. Has to wait until the
        # build order is recorded, or a field hidden now could never be
        # restored to its right place.
        self._refresh_all_models()
        self._on_physics_model_changed()

    # ---- tab 1 --------------------------------------------------------

    def _build_sim_tab(self, wrap) -> None:
        self.add_section_title(wrap, "Simulation")

        # Tooltip on both halves of the row, so hovering anywhere works and
        # no separate help icon is needed.
        help_text = ("Optional label for this run. Used for the output folder "
                     "name and stored in the results file's metadata.")
        row = ctk.CTkFrame(wrap, fg_color="transparent")
        row.pack(fill="x", pady=theme.PAD_XS)
        label = ctk.CTkLabel(row, text="Simulation name", width=220, anchor="w")
        label.pack(side="left", padx=(0, theme.PAD_S))
        entry = ctk.CTkEntry(row, textvariable=self.sim_name_var,
                             placeholder_text="optional; blank uses a timestamp")
        entry.pack(side="left", fill="x", expand=True)
        Tooltip(label, help_text)
        Tooltip(entry, help_text)

        ctk.CTkLabel(wrap, text="Description", anchor="w").pack(
            fill="x", pady=(theme.PAD_S, theme.PAD_XS))
        self.description = ctk.CTkTextbox(wrap, height=60, wrap="word")
        self.description.pack(fill="x")

        # v1.6.7: one switch for every CV's physics
        self.add_divider(wrap)
        self.add_section_title(wrap, "Physics")
        row = ctk.CTkFrame(wrap, fg_color="transparent")
        row.pack(fill="x", pady=theme.PAD_XS)
        label = ctk.CTkLabel(row, text="Overall physics model", width=220, anchor="w")
        label.pack(side="left", padx=(0, theme.PAD_S))
        picker = ctk.CTkOptionMenu(
            row, variable=self.physics_model_var,
            values=list(registry.PHYSICS_MODEL_LABELS.values()),
            command=lambda _v: self._on_physics_model_changed(),
            dynamic_resizing=False, width=260,
        )
        picker.pack(side="left")
        help_text = ("Two-phase equilibrium and polytropic incompressible set the physics model of every control "
                     "volume (the tabs lock their model menus); Custom lets each tab choose. The static-fire option on the Rocket body tab "
                     "works with all three.")
        Tooltip(label, help_text)
        Tooltip(picker, help_text)
        self._physics_desc = ctk.CTkLabel(
            wrap, text="", anchor="w", justify="left", wraplength=560,
            text_color=theme.TEXT_MUTED, font=ctk.CTkFont(size=theme.SIZE_SMALL),
        )
        self._physics_desc.pack(fill="x", padx=(VALUE_INDENT, 0), pady=(theme.PAD_XS, theme.PAD_S), anchor="w")

        self.add_divider(wrap)
        self.add_section_title(wrap, "Output")
        self._checkbox(wrap, self.warnings_var, "Collect warnings",
                       "Runs range checks during the simulation and flags "
                       "results that look physically suspicious: tank "
                       "temperature near critical, O/F outside the trusted CEA "
                       "range, Mach outside the drag model's range.")
        self._checkbox(wrap, self.save_pdf_var, "Generate PDF report",
                       "Write a full run report beside the results JSON: inputs, "
                       "performance, phase breakdown, events, warnings, then every "
                       "plot. Off by default: rendering the graphs adds roughly "
                       "half a minute to the run. You can also generate it later "
                       "from the results page.")
        self._checkbox(wrap, self.save_png_var, "Save graphs as PNGs",
                       "Write each output plot as its own PNG in a graphs/ "
                       "folder beside the results JSON.")

    def _checkbox(self, parent, variable, text: str, help_text: str) -> None:
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", pady=theme.PAD_XS)
        box = ctk.CTkCheckBox(row, text=text, variable=variable)
        box.pack(side="left")
        Tooltip(box, help_text)

    # ---- CV tabs -------------------------------------------------------

    def _build_cv_tab(self, wrap, cv: str) -> None:
        models = self._models[cv]
        default_model = next((m for m in models if m not in registry.UI_HIDDEN_MODELS), models[0])

        # ---- model picker ---------------------------------------------
        self.add_section_title(wrap, "Physics model")
        row = ctk.CTkFrame(wrap, fg_color="transparent")
        row.pack(fill="x", pady=theme.PAD_XS)
        ctk.CTkLabel(row, text="Model", width=220, anchor="w").pack(
            side="left", padx=(0, theme.PAD_S))

        # The var holds the pretty label; model_wire() converts on the way out.
        var = ctk.StringVar(value=registry.model_label(default_model))
        self.model_vars[cv] = var
        menu_models = [m for m in models if m not in registry.UI_HIDDEN_MODELS]
        picker = ctk.CTkOptionMenu(
            row, variable=var,
            values=[registry.model_label(m) for m in menu_models],
            command=lambda _v, c=cv: self._on_model_changed(c),
            dynamic_resizing=False, width=260,
        )
        picker.pack(side="left")
        self._pickers[cv] = picker
        if len(models) == 1:
            # Nothing to choose. Leave it visible so the model is documented,
            # but don't pretend it's a decision.
            picker.configure(state="disabled")

        desc = ctk.CTkLabel(
            wrap, text=registry.model_description(default_model),
            anchor="w", justify="left", wraplength=560,
            text_color=theme.TEXT_MUTED,
            font=ctk.CTkFont(size=theme.SIZE_SMALL),
        )
        desc.pack(fill="x", padx=(VALUE_INDENT, 0),
                  pady=(theme.PAD_XS, theme.PAD_S), anchor="w")
        self._model_desc[cv] = desc

        self.add_divider(wrap)
        self.add_section_title(wrap, "Inputs")

        # ---- fields ----------------------------------------------------
        # Build the union of every model's fields once. Switching models hides
        # and shows them, so a value typed under one model survives a look at
        # another. v1.6.14: fields the backend keeps but the form doesn't show
        # (registry.UI_HIDDEN_FIELDS) are left out.
        title, advanced = _ADVANCED.get(cv, ("", ()))
        ordered: list[str] = []
        for model in models:
            for key in self._schema[(cv, model)]:
                if key not in ordered and key not in registry.UI_HIDDEN_FIELDS:
                    ordered.append(key)

        # A note goes immediately above the first field of every group of two
        # or more inputs where only one may be filled: the alternates (exactly
        # one) and the optional groups (at most one, like the divergence
        # half-angle and length), so the rule is read before the fields it
        # governs. The drag pair needs none, since its row says "or" itself.
        # v1.6.14: single optional inputs get no note; they start filled in
        # with the default a blank would use.
        groups = list(ALTERNATES.get(cv, [])) + [tuple(group) for model in models
                                                 for group in registry.unsteady_schema_optional().get((cv, model), [])]
        note_before: dict[str, tuple[str, ...]] = {}
        for group in groups:
            shown = tuple(k for k in group if k not in registry.UI_HIDDEN_FIELDS)
            if len(shown) >= 2 and _CURVE not in shown:
                note_before.setdefault(shown[0], shown)

        def build(key: str, locked: bool = False) -> None:
            if key in note_before:
                group = note_before[key]
                if len(group) == 2:
                    note = f"Fill in EITHER '{registry.label(group[0])}' OR '{registry.label(group[1])}'."
                else:
                    note = "Fill in exactly ONE of " + ", ".join(f"'{registry.label(k)}'" for k in group) + "."
                self._group_notes.setdefault(cv, []).append((self.add_note(wrap, note), set(group)))
            if key == _CURVE:
                return                  # lives in the drag coefficient's row
            path = f"{cv}.{key}"
            if key == _DRAG:
                self._add_drag_row(wrap, cv)
            elif locked and key == "chamber_regression_rate_scaling_constant":
                self.add_advanced_field(wrap, path, exponent_provider=self.regression_exponent_provider(
                    f"{cv}.chamber_regression_rate_exponent"))
            elif locked:
                self.add_advanced_field(wrap, path)
            else:
                self.add_field(wrap, path)

        for key in ordered:
            if key not in advanced:
                build(key)
        if advanced:
            self.add_divider(wrap)
            self.add_advanced_header(wrap, title)
            for key in advanced:
                if key in ordered:
                    build(key, locked=True)

    def _add_drag_row(self, wrap, cv: str) -> None:
        """v1.6.14: the drag coefficient's entry, then "or" and the drag-curve dropdown on the same row"""
        field = self.add_field(wrap, f"{cv}.{_DRAG}", field_class=DragCoefficientField)
        picker = DragCurvePicker(field, registry.get(_CURVE),
                                 on_change=lambda c=cv: self._sync_drag_row(c),
                                 on_error=self._drag_curve_error)
        picker.pack_kwargs["after"] = field._entry
        picker.pack(**picker.pack_kwargs)
        self.fields[f"{cv}.{_CURVE}"] = picker

    def _sync_drag_row(self, cv: str) -> None:
        """Gray out the drag coefficient while a curve is chosen and the model takes one"""
        field, picker = self.fields.get(f"{cv}.{_DRAG}"), self.fields.get(f"{cv}.{_CURVE}")
        if field is not None and picker is not None:
            field.set_curve_active(picker.has_curve and picker.winfo_manager() == "pack")

    def _drag_curve_error(self, message: str) -> None:
        show_error_list(self, [message], title="Couldn't import that drag curve",
                        subtitle="Nothing was changed.")

    # ==================================================================
    # Model selection
    # ==================================================================

    def _model_of(self, cv: str) -> str:
        return registry.model_wire(self.model_vars[cv].get())

    def _on_model_changed(self, cv: str) -> None:
        """Show the fields the selected model uses, hide the rest."""
        model = self._model_of(cv)
        wanted = set(self._schema.get((cv, model), []))

        for path, field in self.fields.items():
            if not path.startswith(f"{cv}."):
                continue
            self.set_packed(field, path.split(".", 1)[1] in wanted, field.pack_kwargs)
        # v1.6.14: a note shows only when the model has every input it names (Joel's injector has the constant feed
        # loss alone, his flight the drag coefficient alone)
        for note, keys in self._group_notes.get(cv, []):
            self.set_packed(note, keys <= wanted,
                            {"fill": "x", "padx": (VALUE_INDENT, 0), "pady": (theme.PAD_S, theme.PAD_XS)})
        self._sync_drag_row(cv)

        self._model_desc[cv].configure(text=registry.model_description(model))

    def _menu_models(self, cv: str) -> list[str]:
        """The models a CV's menu offers under Custom: the schema's, less the backend-only ones (v1.6.14), unless a
        loaded preset uses one"""
        current = self._model_of(cv)
        return [m for m in self._models[cv] if m not in registry.UI_HIDDEN_MODELS or m == current]

    def _refresh_all_models(self) -> None:
        for cv in self._models:
            self._on_model_changed(cv)

    def _physics_model(self) -> str:
        return registry.physics_model_wire(self.physics_model_var.get())

    def _on_physics_model_changed(self) -> None:
        """v1.6.7: a named physics model sets and locks each CV's model menu; Custom unlocks them. v1.6.8: the
        rocket body's menu keeps static fire beside the model's own flight model, since static fire is a test mode
        rather than physics."""
        wire = self._physics_model()
        self._follow_model_defaults(wire)
        models = backend_bridge.physics_models().get(wire)
        for cv, picker in self._pickers.items():
            if len(self._models[cv]) == 1:
                continue
            choices = self._menu_models(cv)
            if models and cv == "CV6_trajectory":
                choices = [models[cv], "static_fire"]
                if self._model_of(cv) not in choices:
                    self.model_vars[cv].set(registry.model_label(models[cv]))
                picker.configure(values=[registry.model_label(m) for m in choices], state="normal")
            elif models:
                self.model_vars[cv].set(registry.model_label(models[cv]))
                picker.configure(values=[registry.model_label(m) for m in choices], state="disabled")
            else:
                picker.configure(values=[registry.model_label(m) for m in choices], state="normal")
            self._on_model_changed(cv)
        self._physics_desc.configure(text=registry.physics_model_description(wire))

    def _model_default(self, cv: str, key: str, wire: str):
        """The pair a field starts on under a physics model: the model's own default (Joel's ideal c* and nozzle),
        else the registry's"""
        pair = backend_bridge.physics_model_defaults().get(wire, {}).get(cv, {}).get(key)
        return pair if pair is not None else registry.get(key).default

    def _follow_model_defaults(self, wire: str) -> None:
        """v1.6.14: on a change of physics model, every field still showing the old model's default moves to the new
        model's, so the polytropic incompressible model shows c* efficiency 1 and an ideal nozzle; a value the user changed stays"""
        old, self._defaults_wire = self._defaults_wire, wire
        if old == wire:
            return
        for path, field in self.fields.items():
            cv, key = path.split(".", 1)
            if key == _CURVE:
                continue
            before, after = self._model_default(cv, key, old), self._model_default(cv, key, wire)
            if before != after and _shows(field, before):
                if after is None:
                    field.clear()
                else:
                    self._show_default(field, after)

    def _show_default(self, field, pair) -> None:
        """A default in the field, in the user's unit system (as a fresh form shows it)"""
        field.from_pair(pair)
        if not field.depends_on_sibling:     # the regression coefficient keeps its default's convention
            field.set_system(self.system)

    # ==================================================================
    # Serialisation
    # ==================================================================

    def to_config(self) -> dict:
        cv_inputs: dict = {}
        for cv in self._models:
            model = self._model_of(cv)
            block: dict = {"model": model}
            # Only the selected model's fields. A value typed under a different
            # model stays on screen but never reaches the config.
            for key in self._schema.get((cv, model), []):
                field = self.fields.get(f"{cv}.{key}")
                if field is not None:
                    block[key] = field.to_pair()
            cv_inputs[cv] = block

        return {
            "config": {
                "metadata": {
                    "simulation_type": "unsteady",
                    "simulation_name": self.sim_name_var.get().strip(),
                    "simulation_description": self.description.get("0.0", "end").strip(),
                    "expected_output": "",
                    "warnings": bool(self.warnings_var.get()),
                    "save_to_pdf": bool(self.save_pdf_var.get()),
                    "save_to_png": bool(self.save_png_var.get()),
                },
                "rocket_inputs": cv_inputs,
            },
            "simulation_settings_override": {**self._settings_override, "physics_model": self._physics_model()},
        }

    def from_config(self, config: dict) -> None:
        block = config.get("config") or {}
        metadata = block.get("metadata") or {}
        # v1.6.2: presets saved before a key was renamed still fill the right field
        cv_inputs = backend_bridge.migrate_unsteady_inputs(block.get("rocket_inputs") or {})
        if not cv_inputs:
            raise ValueError("no rocket_inputs block")

        self.sim_name_var.set(str(metadata.get("simulation_name", "") or ""))
        self.description.delete("0.0", "end")
        self.description.insert("0.0", str(metadata.get("simulation_description", "") or ""))
        self.warnings_var.set(bool(metadata.get("warnings", True)))
        self.save_pdf_var.set(bool(metadata.get("save_to_pdf", False)))
        self.save_png_var.set(bool(metadata.get("save_to_png", False)))

        # v1.6.7: a config saved before the setting existed ran each CV's own model, which is Custom
        self._settings_override = dict(config.get("simulation_settings_override") or {})
        # v1.6.17: an older config's model names ("leo", "joel_SPI", …) move to the current ones, as in the backend
        physics_model = backend_bridge.current_model_name(self._settings_override.pop("physics_model", None) or "custom")

        # Models first, so the right fields are visible before they're filled.
        for cv, cv_block in cv_inputs.items():
            if cv not in self.model_vars or not isinstance(cv_block, dict):
                continue
            model = backend_bridge.current_model_name(cv_block.get("model"))
            if model in self._models.get(cv, []):
                self.model_vars[cv].set(registry.model_label(model))

        # v1.6.14: the form shows the ullage factor only; a preset with the volume fraction f gets f / (1 - f)
        tank = cv_inputs.get("CV1_tank") or {}
        fraction = _number(tank.get("tank_ullage_volume_fraction"))
        if fraction is not None and 0 < fraction < 1 and _number(tank.get("tank_ullage_factor")) is None \
                and _number(tank.get("tank_internal_length")) is None:
            tank["tank_ullage_factor"] = [fraction / (1.0 - fraction), "."]

        # A key the preset leaves blank or out starts on its default (the physics model's own, v1.6.14), which is
        # what the run uses: the optional inputs, and Joel's c* and nozzle. A blank in an optional group with another
        # key filled stays blank (the divergence length sets the half-angle).
        filled = backend_bridge._is_filled
        partners = {k: group for groups in registry.unsteady_schema_optional().values() for group in groups for k in group}
        for path, field in self.fields_in_load_order():
            cv, key = path.split(".", 1)
            cv_block = cv_inputs.get(cv) or {}
            default = None
            if filled(cv_block.get(key)):
                field.from_pair(cv_block[key])
                continue
            if key != _CURVE and not any(filled(cv_block.get(k)) for k in partners.get(key, ()) if k != key):
                default = self._model_default(cv, key, physics_model)
            if default is not None:
                self._show_default(field, default)
            elif key in cv_block:
                field.from_pair(cv_block[key])  # blank, in the unit the preset saved it in
            else:
                field.clear()

        self._defaults_wire = physics_model
        self.physics_model_var.set(registry.physics_model_label(physics_model))
        self._refresh_all_models()
        self._on_physics_model_changed()

    # ==================================================================
    # Backend
    # ==================================================================

    def _validate(self, config: dict) -> list[str]:
        return backend_bridge.validate_unsteady_config(config)

    def _preflight(self, config: dict) -> dict:
        rocket_inputs = (config.get("config") or {}).get("rocket_inputs") or {}
        return backend_bridge.preflight_unsteady(rocket_inputs)

    def _default_run_name(self) -> str:
        return self.sim_name_var.get().strip() or super()._default_run_name()

    def reset_to_defaults(self) -> None:
        super().reset_to_defaults()
        self.sim_name_var.set("")
        self.description.delete("0.0", "end")
        self.warnings_var.set(True)
        self.save_pdf_var.set(False)
        self.save_png_var.set(False)
        for cv, models in self._models.items():
            self.model_vars[cv].set(registry.model_label(models[0]))
        self._settings_override = {}
        self._defaults_wire = _DEFAULT_PHYSICS
        self.physics_model_var.set(registry.physics_model_label(_DEFAULT_PHYSICS))
        self._refresh_all_models()
        self._on_physics_model_changed()
        self._clean_snapshot = self.to_config()


def _number(value):
    """The number in a config value ([value, unit] or bare), in SI, or None when blank or not a number"""
    try:
        number = vc.pair_to_SI(value)
    except (ValueError, KeyError, TypeError):
        return None
    return number if isinstance(number, (int, float)) and not isinstance(number, bool) else None


def _shows(field, pair) -> bool:
    """True when a field holds this default pair (blank for None), compared in SI"""
    if pair is None:
        return field.is_blank()
    shown, wanted = field.get_si(), _number(pair)
    return shown is not None and wanted is not None and abs(shown - wanted) <= 1e-9 * max(1.0, abs(wanted))
