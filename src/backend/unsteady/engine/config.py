"""
Parses .jsonc inputs, merges them with default settings, and validates them. 
References to 'legacy' names generally refer to versions before v1.7 unless stated otherwise. 
"""

import json5, os, math
from pathlib import Path
from src.common.variable_conversions import pair_to_SI, regression_pair_to_SI
from src.common import variable_conversions as vc
from src.common import output_registry as outputs
from src.backend.unsteady.physics.N2O_properties import N2O_properties as N2O
from src.backend.unsteady.physics.CVs.CV6_trajectory import drag_curve_arrays

# load .jsonc inputs file
# takes a filepath str, returns a dict
def _load_jsonc(filepath: str) -> dict:
    if not os.path.exists(filepath):
        raise FileNotFoundError(f"Configuration file not found: {filepath}")
    
    with open(filepath, 'r', encoding='utf-8') as f:
        return json5.load(f)

# load simulation settings
# overrides default simulation settings with any user-provided settings
def _merge_settings(default_settings: dict, user_settings: dict) -> dict:
    merged = default_settings.copy()
    
    for key, value in user_settings.items():
        # if both are dictionaries (ie nested settings), merge them recursively
        if isinstance(value, dict) and key in merged and isinstance(merged[key], dict):
            merged[key].update(value)
        else:
            # otherwise, just overwrite the default with the user's value
            merged[key] = value
            
    return merged


# keys that were renamed, {CV: {old key: new key}}; configs using old names still load
LEGACY_INPUT_KEYS = {
    "CV1_tank": {"tank_ullage_fraction": "tank_ullage_factor"},
}
LEGACY_MODELS = {"joel_quasi_steady": "0D_quasi_steady", "joel_frozen": "1D_frozen", "joel_SPI": "SPI"}

def _migrate_legacy_inputs(user_rocket_inputs: dict) -> tuple[dict, dict]:
    """
    Returns a copy of the CV inputs with every filled legacy key moved to its new name, and {old: new} for the ones
    that were moved. An unfilled legacy key (the UI writes unused alternates as [null, unit]) is dropped silently.
    """
    migrated = {cv: (dict(block) if isinstance(block, dict) else block) for cv, block in user_rocket_inputs.items()}
    moved = {}
    for cv, block in migrated.items():
        if isinstance(block, dict) and block.get("model") in LEGACY_MODELS:
            moved[block["model"]] = block["model"] = LEGACY_MODELS[block["model"]]
            _fill_blanks(block, PHYSICS_MODEL_DEFAULTS["polytropic_incompressible"].get(cv, {}))
    for cv, renames in LEGACY_INPUT_KEYS.items():
        block = migrated.get(cv)
        if not isinstance(block, dict):
            continue
        for old, new in renames.items():
            if old not in block:
                continue
            value = block.pop(old)
            if not _is_filled(value):
                continue
            if _is_filled(block.get(new)):
                raise ValueError(f"{cv} has both '{old}' and '{new}' filled in. '{old}' is the old name for '{new}', so there is no way to tell which one you meant. Remove '{old}'.")
            block[new] = value
            moved[old] = new
    return migrated, moved

# the drag curve is a table, {"name": ..., "points": [...]}
TEXT_INPUTS = ("rocket_drag_curve",)

def _check_input(cv_name: str, key: str, value) -> None:
    """
    checks one input's form, before anything uses it. A number comes as a [value, unit] pair (or a bare number, already SI) whose unit measures the right quantity; a text input is a name
    """
    if key in TEXT_INPUTS:
        drag_curve_arrays(value) # raises with the reason
        return
    if isinstance(value, (list, tuple)):
        if len(value) != 2:
            raise ValueError(f"{cv_name} {key} must be a [value, unit] pair, got {value!r}.")
        number, unit = value
    else:
        number, unit = value, None
    if isinstance(number, bool) or not isinstance(number, (int, float)) or not math.isfinite(number):
        raise ValueError(f"{cv_name} {key} must be a number, got {number!r}.")
    spec_key = key.replace("diameter", "radius")
    if unit is None or key == "chamber_regression_rate_scaling_constant" or not outputs.has(spec_key):
        return
    expected = outputs.get(spec_key).category
    if expected in vc.SI_UNITS and vc.SI_UNITS[vc.category_of(unit)] != vc.SI_UNITS[expected]:
        raise ValueError(f"{cv_name} {key} is given in '{unit}', a unit of {vc.category_of(unit)}, but it needs a unit of {expected}, like '{vc.SI_UNITS[expected]}'.")

# numbers that only have meaning on one side of zero, or as a fraction (the sign of a value doesn't depend on its unit, so these are checked on the number as given)
_POSITIVE = ("tank_internal_diameter", "tank_oxidizer_mass", "tank_internal_length", "sigmoid_steepness", "injector_hole_diameter", "chamber_fuel_length", "chamber_fuel_density", "chamber_fuel_external_diameter", "chamber_fuel_internal_diameter", "chamber_fuel_mass", "chamber_regression_rate_scaling_constant", "chamber_regression_rate_exponent", "nozzle_throat_diameter", "nozzle_exit_diameter", "rocket_dry_mass", "rocket_outer_diameter")
_NON_NEGATIVE = ("valve_time_constant", "sigmoid_half_time", "feed_pressure_loss", "pre_chamber_diameter", "pre_chamber_length", "post_chamber_diameter", "post_chamber_length", "rocket_drag_coefficient", "drogue_parachute_drag_coefficient", "drogue_parachute_diameter", "main_parachute_drag_coefficient", "main_parachute_diameter", "main_parachute_deployment_altitude_agl")
_FRACTION = ("injector_discharge_coefficient", "chamber_cstar_efficiency") # above 0, at most 1

def _check_ranges(validated_cv_args: dict) -> None:
    for cv_name, cv_data in validated_cv_args.items():
        for key, value in cv_data["kwargs"].items():
            if key in TEXT_INPUTS:
                continue
            number = value[0] if isinstance(value, (list, tuple)) else value
            unit = value[1] if isinstance(value, (list, tuple)) else None
            shown = f"{number} {unit}" if unit not in (None, "", ".") else f"{number}"
            if key in _POSITIVE and not number > 0:
                raise ValueError(f"{cv_name} {key} ({shown}) must be above 0.")
            if key in _NON_NEGATIVE and not number >= 0:
                raise ValueError(f"{cv_name} {key} ({shown}) must be at least 0.")
            if key in _FRACTION and not 0 < number <= 1:
                raise ValueError(f"{cv_name} {key} ({shown}) must be above 0 and at most 1.")
            if key == "injector_number_of_holes" and not (number >= 1 and float(number).is_integer()):
                raise ValueError(f"{cv_name} {key} ({shown}) must be a whole number, at least 1.")

# validates user input for each control volume, returns full dictionary of inputs
def _validate_and_unpack_CVs(user_rocket_inputs: dict, schema: dict):
    validated_cv_args = {}
    expected_cvs = ["CV1_tank", "CV2_valve", "CV3_injector", "CV4_chamber", "CV5_nozzle", "CV6_trajectory"]

    for cv_name in expected_cvs:
        if cv_name not in user_rocket_inputs:
            raise KeyError(f"Missing section '{cv_name}' in user inputs.")
            
        cv_user_data = user_rocket_inputs[cv_name]
        if not isinstance(cv_user_data, dict):
            raise ValueError(f"'{cv_name}' must be a block of inputs, {{\"model\": ..., \"input\": [value, unit], ...}}, got {cv_user_data!r}.")
        selected_model = cv_user_data.get("model")
        
        if not selected_model:
            raise KeyError(f"'{cv_name}' is missing the 'model' key.")
            
        if cv_name not in schema or selected_model not in schema[cv_name]:
            raise ValueError(f"Unknown model '{selected_model}' for '{cv_name}'.")
            
        required_keys = schema[cv_name][selected_model]
        unpacked_args = {}
        
        # check all items required are present
        for item in required_keys:
            if isinstance(item, dict):
                filled = [k for k in item if _is_filled(cv_user_data.get(k))]
                if len(filled) > 1:
                    raise ValueError(f"{cv_name} ({selected_model} model) has {' and '.join(filled)} filled in. Fill at most one of {', '.join(item)} (each determines the others), or leave them all blank to use the default.")
                if filled:
                    unpacked_args[filled[0]] = cv_user_data[filled[0]]
                else:
                    unpacked_args.update({k: default for k, default in item.items() if default is not None})

            elif isinstance(item, list):
                # handle 'one or the other' inputs (only one should ever be present)
                filled = [k for k in item if _is_filled(cv_user_data.get(k))]
                if not filled:
                    raise KeyError(f"Missing input for {cv_name} ({selected_model} model). Exactly one of these must have a value: {item}")
                if len(filled) > 1:
                    raise ValueError(
                        f"{cv_name} ({selected_model} model) has {' and '.join(filled)} filled in. Exactly one of {', '.join(item)} may have a value: each one replaces the others, so there is no way to tell which one you meant. Clear all but one.")

                unpacked_args[filled[0]] = cv_user_data[filled[0]]
                
            else:
                # handle standard single required keys
                if not _is_filled(cv_user_data.get(item)):
                    raise KeyError(f"Missing required input '{item}' for {cv_name} ({selected_model} model).")
                unpacked_args[item] = cv_user_data[item]
            
        for key, value in unpacked_args.items():
            _check_input(cv_name, key, value)
        validated_cv_args[cv_name] = {
            "model_name": selected_model,
            "kwargs": unpacked_args
        }
    
    _check_ranges(validated_cv_args)
    _validate_geometry(validated_cv_args)
    
    return validated_cv_args

# reject rocket geometry that cannot physically exist
def _validate_geometry(validated_cv_args: dict) -> None:
    def value_of(cv_name: str, key: str):
        pair = validated_cv_args.get(cv_name, {}).get("kwargs", {}).get(key)
        return None if pair is None else pair_to_SI(pair)

    fuel_outer = value_of("CV4_chamber", "chamber_fuel_external_diameter")
    fuel_inner = value_of("CV4_chamber", "chamber_fuel_internal_diameter")
    rocket_outer = value_of("CV6_trajectory", "rocket_outer_diameter")

    # the ullage inputs only have meaning in these ranges; 0 is refused too since a tank with no vapor space isn't saturated
    ullage_factor = value_of("CV1_tank", "tank_ullage_factor")
    ullage_volume_fraction = value_of("CV1_tank", "tank_ullage_volume_fraction")
    if ullage_factor is not None and ullage_factor <= 0:
        raise ValueError(f"CV1_tank ullage factor ({ullage_factor}) must be above 0. It is the vapor volume over the liquid volume, and a self-pressurizing tank needs some vapor space.")
    if ullage_volume_fraction is not None and not (0 < ullage_volume_fraction < 1):
        raise ValueError(f"CV1_tank ullage volume fraction ({ullage_volume_fraction}) must be above 0 and below 1. It is the share of the tank's volume that is vapor: at 0 there is no vapor space, and at 1 there is no liquid left to start from.")
    # launch rail, launch-day air and drag curve
    rail_length = value_of("CV6_trajectory", "rail_length")
    button_height = value_of("CV6_trajectory", "rail_button_height")
    air_temperature = value_of("CV6_trajectory", "launch_air_temperature")
    if rail_length is not None and rail_length <= 0:
        raise ValueError(f"CV6_trajectory rail length ({rail_length} m) must be above 0. Spaceport America Cup rails are 5.2 m.")
    if button_height is not None and rail_length is not None and not (0 <= button_height < rail_length):
        raise ValueError(f"CV6_trajectory rail button height ({button_height} m) must be at least 0 and less than the rail length ({rail_length} m). It is the height of the upper rail button above the nozzle exit: the rocket leaves the rail when that button passes the top.")
    if air_temperature is not None and not (223.15 <= air_temperature <= 328.15):
        raise ValueError(f"CV6_trajectory launch-day air temperature ({air_temperature - 273.15:.1f} C) must be between -50 C and 55 C.")
    launch_angle = value_of("CV6_trajectory", "rocket_launch_angle")
    if launch_angle is not None and not abs(launch_angle) < math.pi / 2:
        raise ValueError(f"CV6_trajectory launch angle ({math.degrees(launch_angle):g} deg) must be between -90 and 90 deg from vertical: the rail has to point above the horizon.")
    throat, exit_ = value_of("CV5_nozzle", "nozzle_throat_diameter"), value_of("CV5_nozzle", "nozzle_exit_diameter")
    if throat is not None and exit_ is not None and exit_ < throat:
        raise ValueError(f"CV5_nozzle exit diameter ({exit_} m) is smaller than the throat ({throat} m). The nozzle has to widen after the throat.")

    # nozzle losses
    half_angle = value_of("CV5_nozzle", "nozzle_divergence_half_angle")
    divergence_length = value_of("CV5_nozzle", "nozzle_divergence_length")
    nozzle_efficiency = value_of("CV5_nozzle", "nozzle_efficiency")
    if half_angle is not None and not (0 <= half_angle < math.pi / 2):
        raise ValueError(f"CV5_nozzle divergence half-angle ({math.degrees(half_angle):g} deg) must be at least 0 and below 90 deg. Conical nozzles run 12 to 18 deg.")
    if divergence_length is not None and divergence_length <= 0:
        raise ValueError(f"CV5_nozzle divergence length ({divergence_length} m) must be above 0.")
    if nozzle_efficiency is not None and not (0 < nozzle_efficiency <= 1):
        raise ValueError(f"CV5_nozzle efficiency ({nozzle_efficiency}) must be above 0 and at most 1. It scales the thrust for losses the model doesn't cover (friction, heat transfer, two-phase flow); 0.95 to 0.99 is typical.")

    # the feed system takes this share of the tank-to-chamber pressure drop
    feed_loss_fraction = value_of("CV3_injector", "feed_pressure_loss_fraction")
    if feed_loss_fraction is not None and not (0 <= feed_loss_fraction < 1):
        raise ValueError(f"CV3_injector feed pressure loss fraction ({feed_loss_fraction}) must be at least 0 and below 1. It is the share of the tank-to-chamber pressure drop lost in the feed line and valve; MRT's hot fires measured 0.21 to 0.34.")

    if fuel_inner is not None and fuel_outer is not None and fuel_inner >= fuel_outer:
        raise ValueError(f"CV4_chamber fuel internal diameter ({fuel_inner} m) is at or above its external diameter ({fuel_outer} m). The port cannot be as wide as the grain.")

    if fuel_outer is not None and rocket_outer is not None and fuel_outer > rocket_outer:
        raise ValueError(f"CV4_chamber fuel external diameter ({fuel_outer} m) exceeds the rocket outer diameter ({rocket_outer} m). The grain does not fit inside the airframe.")


# true if a config entry actually carries a value
def _is_filled(value) -> bool:
    if value is None:
        return False
    if isinstance(value, (list, tuple)):
        return len(value) > 0 and value[0] is not None and value[0] != ""
    return value != ""

_STATIC_DATA = Path(__file__).parents[4] / "src" / "backend" / "unsteady" / "static_data"

# the "Overall physics model" simulation setting. "custom" runs the model each CV block names; the others set every CV, and the N2O property table
PHYSICS_MODELS = {
    "two_phase_equilibrium": {"CV1_tank": "saturated_equilibrium", "CV2_valve": "smoothstep", "CV3_injector": "NHNE", "CV4_chamber": "0D_quasi_steady", "CV5_nozzle": "1D_frozen", "CV6_trajectory": "2dof"},
    "polytropic_incompressible": {"CV1_tank": "joel_polytropic", "CV2_valve": "instant", "CV3_injector": "SPI", "CV4_chamber": "0D_quasi_steady", "CV5_nozzle": "1D_frozen", "CV6_trajectory": "joel_1dof"},
}
PHYSICS_MODEL_N2O_TABLES = {"two_phase_equilibrium": "lemmon_span", "polytropic_incompressible": "perry"}
# names from before v1.7; a config using one runs, with the init_deprecated_inputs advisory
LEGACY_PHYSICS_MODELS = {"leo": "two_phase_equilibrium", "joel": "polytropic_incompressible"}
PHYSICS_MODEL_DEFAULTS = {
    "polytropic_incompressible": {"CV4_chamber": {"chamber_cstar_efficiency": [1.0, "."]}, "CV5_nozzle": {"nozzle_divergence_half_angle": [0.0, "deg"], "nozzle_efficiency": [1.0, "."]}},
}

# fill in defaults where a blank was left. 
def _fill_blanks(block: dict, defaults: dict) -> None:
    for key, value in defaults.items():
        if key == "nozzle_divergence_half_angle" and _is_filled(block.get("nozzle_divergence_length")):
            continue
        if not _is_filled(block.get(key)):
            block[key] = value

# CV blocks with each CV's model set by the overall physics model
def apply_physics_model(CV_inputs: dict, physics_model: str | None) -> dict:
    if physics_model in (None, "", "custom"):
        return CV_inputs
    if physics_model not in PHYSICS_MODELS:
        raise ValueError(f"Unknown physics_model '{physics_model}' in the simulation settings. Use 'custom' (each CV's own model), {' or '.join(repr(m) for m in PHYSICS_MODELS)}.")
    blocks = {cv: (dict(block) if isinstance(block, dict) else block) for cv, block in CV_inputs.items()}
    for cv, model in PHYSICS_MODELS[physics_model].items():
        block = blocks.get(cv)
        if isinstance(block, dict) and not (cv == "CV6_trajectory" and block.get("model") == "static_fire"):
            block["model"] = model
        if isinstance(block, dict):
            _fill_blanks(block, PHYSICS_MODEL_DEFAULTS.get(physics_model, {}).get(cv, {}))
    return blocks

# renames legacy keys, applies the overall physics model, then checks every CV block against the schema and the physical ranges
def validate_rocket_inputs(CV_inputs: dict, schema_filepath: str | Path = _STATIC_DATA / "input_schema.jsonc", physics_model: str | None = None) -> tuple[dict, dict]:
    CV_inputs, deprecated_inputs = _migrate_legacy_inputs(CV_inputs)
    CV_inputs = apply_physics_model(CV_inputs, physics_model)
    try:
        return _validate_and_unpack_CVs(CV_inputs, _load_jsonc(schema_filepath)), deprecated_inputs
    except KeyError as exc:
        if physics_model not in PHYSICS_MODELS:
            raise
        raise KeyError(f"{exc.args[0]} The overall physics model ('{physics_model}') picks every CV's model, so the inputs of that model are needed even where the config chose another.") from None

def load_unsteady_config(user_inputs_filepath: str | Path,  defaults_filepath: str | Path = _STATIC_DATA / "default_simulation_settings.jsonc",  schema_filepath: str | Path = _STATIC_DATA / "input_schema.jsonc") -> dict:
    """
    Loads and merges full engine configuration
    user_inputs_filepath (str): the file path to the unsteady inputs json file
    defaults_filepath (str): the file path to the default simulation settings (inside static_data; user can override any default value by including it in their inputs)
    schema_filepath (str): the file path to the CV model registry (contains all necessary inputs for each physical model for each CV)
    """
    
    # load files
    user_config = _load_jsonc(user_inputs_filepath)
    defaults_config = _load_jsonc(defaults_filepath)

    # the defaults file wraps everything in a top-level "simulation_settings"
    # key; unwrap it so callers can read phase_max_times / solver directly
    defaults = defaults_config.get("simulation_settings", defaults_config)
    
    # merge default & user input simulation settings
    # user inputs override default settings
    overrides = user_config.get("simulation_settings_override", {})
    if overrides:
        final_settings = _merge_settings(defaults, overrides)
    else:
        final_settings = defaults
    # the overall physics model
    physics_model = final_settings.get("physics_model") or "custom"
    renamed_model = {physics_model: LEGACY_PHYSICS_MODELS[physics_model]} if physics_model in LEGACY_PHYSICS_MODELS else {}
    physics_model = LEGACY_PHYSICS_MODELS.get(physics_model, physics_model)
    final_settings = {**final_settings, "physics_model": physics_model}
    if physics_model in PHYSICS_MODEL_N2O_TABLES:
        final_settings["N2O_properties"] = PHYSICS_MODEL_N2O_TABLES[physics_model]
    # the saturated N2O property table is a simulation setting
    N2O_table = final_settings.get("N2O_properties", N2O.DEFAULT_TABLE)
    if N2O_table not in N2O.available_N2O_tables():
        raise ValueError(f"Unknown N2O property table '{N2O_table}' in simulation settings. Available: {', '.join(N2O.available_N2O_tables())}.")
        
    # get rocket inputs
    config = user_config.get("config", {})
    if not config:
        raise KeyError("Missing 'config' block in user JSON.")
    
    # get metadata
    metadata = config.get("metadata", {})
    if not metadata:
        raise KeyError("Missing rocket inputs metadata")
    
    # get control volume inputs
    CV_inputs = config.get("rocket_inputs", {})
    if not CV_inputs:
        raise KeyError("Missing rocket inputs 'CV_inputs'")

    # rename legacy keys, then unpack & validate CVs; ensure all required inputs are present
    validated_cvs, deprecated_inputs = validate_rocket_inputs(CV_inputs, schema_filepath, physics_model)
    deprecated_inputs = {**renamed_model, **deprecated_inputs}
    
    # define rocket_inputs dictionary
    rocket_inputs = {}
    cv_models = {}
    
    # get CV model names & put into CV_models
    for cv_name, cv_data in validated_cvs.items():
        cv_models[cv_name] = cv_data["model_name"]
        # dump CV args into rocket_inputs as well
        for param_key, param_value in cv_data["kwargs"].items():
            rocket_inputs[param_key] = param_value

    # the regression coefficient a is the one input whose unit depends on another input.
    # its dimensions are a function of the exponent n. see REGRESSION COEFFICIENT in variable_conversions.
    regression_n = pair_to_SI(rocket_inputs.get("chamber_regression_rate_exponent"))

    # clean and standardize rocket inputs
    rocket_inputs_cleaned = {}
    for key, val in rocket_inputs.items():
        # convert to SI
        if key == "chamber_regression_rate_scaling_constant":
            newval = regression_pair_to_SI(val, regression_n)
        else:
            newval = pair_to_SI(val) # v1.6.6: passes text values (the drag curve's name) through
        # convert diameters to radii
        if "diameter" in key:
            p1, p2 = key.split("diameter")
            newkey = f"{p1}radius{p2}"
            newval = newval/2
        else:
            newkey = key
        # add newkey, newval to dict
        rocket_inputs_cleaned[newkey] = newval

    # add list of currently used CV models to rocket_inputs_cleaned
    rocket_inputs_cleaned["CV_models"] = cv_models
    rocket_inputs_cleaned["physics_model"] = physics_model
    # renamed keys the config still used, {old: new}, picked up by warn_initialization_limits
    if deprecated_inputs:
        rocket_inputs_cleaned["deprecated_inputs"] = deprecated_inputs

    return {
        "simulation_settings": final_settings,
        "rocket_inputs": rocket_inputs_cleaned,
        "metadata": metadata
    }

