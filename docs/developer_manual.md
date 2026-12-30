# MRT Steady-Unsteady Flight Simulator Program Reference

--- 

## Table of contents

1. [Introduction](#1-Introduction)
2. [The input system](#2-The-input-system)
3. [Testing suite](#3-Testing-suite)
4. [Backend: Steady](#4-Backend-Steady)
5. [Backend: Unsteady](#5-Backend-Unsteady)

---

## 1. Introduction

Steady operates at a fixed point, neglecting any transient effects. It does algebraic hotfire performance, iterating over the fuel mass to hit a target apogee. It can also run parametric sweeps over inputs. It is useful for comparing a range of possible rocket designs, but any single run has a large margin of error. 

Unsteady is a six control volume ODE integration program that takes the rocket through ignition, the main burn, blowout, and post-burn flight. Takes longer and demands more inputs, but more accurate. 

Both programs take in and output a JSON file. You can find their main entry points in `src\backend\steady\steady_main.py\run_steady()` and `src\backend\unsteady\engine\phase_runner.py\run_unsteady()`, respectively. 

In general, the program is organized into three file trees: 
- `src\`: Contains all of the main code for the backend, UI, and interlinking stuff. 
- `user_data\`: Contains simulation presets, past saved runs, and user settings for the UI. 
- `src\backend\{steady,unsteady}\static_data\` folders: contains N2O saturation data, CEA combustion tables, atmosphere data, the PROPEP table, and more. 

The UI is a customtkinter interface that allows a user to easily interact with both. It never touches the physics or engine and was made by an LLM. The important part is that it works. 

### 1.1 Development setup

The `dev branch` contains additional tools to make editing the codebase easier

### Requirements

| Requirement | Version | Notes |
| :--- | :--- | :--- |
| **[Python](https://www.python.org/downloads/)** | 3.13 | Earlier 3.10+ likely works but is untested. |
| **[Git](https://git-scm.com/downloads)** | any recent | For cloning the repository. |
| **[Microsoft C++ Build Tools](https://visualstudio.microsoft.com/visual-cpp-build-tools/)** | *(Windows only)* | Select **Desktop development with C++**, **MSVC v14.x**, and **Windows 10/11 SDK**. Needed because a couple of scientific-Python wheels compile from source on Windows. |
| **[Inno Setup 6](https://jrsoftware.org/isdl.php)** | *(only for building the installer)* | Not required for running from source. |

### Clone and install

Open a terminal in the project root (the folder that contains `requirements.txt`):

```bash
git clone https://github.com/Leo11235/MRT-Steady-Unsteady
cd MRT-Steady-Unsteady
```

<details>
<summary><b>Windows</b></summary>

```powershell
py -3.13 -m venv .venv
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
.venv\Scripts\activate
python -m pip install -U pip setuptools wheel
python -m pip install -r requirements.txt
```

</details>

<details>
<summary><b>macOS / Linux</b></summary>

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -U pip setuptools wheel
python -m pip install -r requirements.txt
```
</details>


### Running from source

With the venv activated, from the project root:

```bash
python -m src.ui.main
```

The GUI launches full-screen on your primary display.

<details>
<summary><b>Subsequent sessions</b> (once the venv is set up)</summary>

```powershell
# Windows
.venv\Scripts\activate
python -m src.ui.main
```

```bash
# macOS / Linux
source .venv/bin/activate
python -m src.ui.main
```

</details>


---

## 2. The input system

Inputs to both steady and unsteady are passed entirely through JSONs. **Every physical value in a config file is a `[value, unit]` pair.** For example: 

```jsonc
"chamber_pressure": [3447000, "Pa"],
"launch_angle": [6, "deg"],
"drag_coefficient": [0.641606, "."],
```

All values are converted to SI before being sent to the physics, then back to the user's preferred unit format. The user-facing unit system options are SI (International System), IMP (Imperial), and MRT (mishmash of SI and IMP; MRT's engineers like to use kg for masses, inches for lengths, etc). 

A `"."` for the unit pair symbolizes a dimensionless input. Unused alternatives (the "one or the other" fields) use `null` for the value and keep their unit: `"tank_internal_length": [null, "m"]`. Model selectors in unsteady (e.g., `"model": "SPI"`), the unsteady drag curve (`"rocket_drag_curve": "invented_test_curve"`) and `"liquid_oxidizer_type"` / `"solid_fuel_type"` in steady are an exception to all this and use plain strings rather than pairs. 

### 2.0 The unsteady schema

`src/backend/unsteady/static_data/input_schema.jsonc` lists, for every CV and model, the inputs that model needs. An entry is one of three things:
- a key: required;
- a list of keys: alternatives, exactly one of which must be filled (`["tank_ullage_factor", "tank_ullage_volume_fraction", "tank_internal_length"]`, `["rocket_drag_coefficient", "rocket_drag_curve"]`);
- a dict of keys: an optional group (v1.6.5). At most one key may be filled; if none is, every key with a non-null default takes it: `{"nozzle_divergence_half_angle": [15.0, "deg"], "nozzle_divergence_length": null}`.

The UI builds its forms, notes and validation from the same file, so a new model or input added there shows up in the form without UI changes (it still needs a `FieldSpec` in `field_registry.py` for its label and help text).

`engine/config.py` checks every input before anything runs (v1.6.6): a number must be a finite `[value, unit]` pair whose unit measures the right quantity (compared through the output registry's category for that key), text inputs must be names, and values must lie in their ranges (positive sizes and masses, fractions in (0, 1], a whole number of injector holes, a launch angle within ±90°, and so on). `tools/input_fuzz.py` in the change log folder feeds it about a hundred broken configs.

### 2.1 `src/common/variable_conversions.py`

`src/common/variable_conversions.py` is responsible for converting all input units to SI, and back to their original unit system. 


Categories include length, area, volume, mass, density, pressure, temperature, time, angle, velocity, acceleration, force, impulse, mass flow, molar mass, dimensionless. The table below shows what the main functions in the file do. 


| Function | Does |
|---|---|
| `to_SI(value, unit)` / `from_SI(value, unit)` | scalar conversion |
| `convert(value, from_unit, to_unit)` | between any two same-category units |
| `pair_to_SI(pair)` | takes a `[value, pair]` list and returns an SI float of the value: `[6, "deg"] --> 0.1047` |
| `pair_from_SI(value, unit)` | the inverse, returns a pair |
| `block_to_SI(block, skip=("model",))` | whole dict of pairs at once |
| `category_of(unit)`, `units_in_category(cat)`, `is_known_unit(unit)` | registry queries |
| `unit_for_system(category, system)` | display unit for SI / IMP / MRT |


### 2.2 Random notes

- One quirk of the program is that all three systems (SI/IMP/MRT) are user oriented rather than science/physics oriented. This means that, using SI as an example, the launch angle is in degrees rather than radians by default. Hardware lengths are in cm, and distances are in meters. Not exactly SI, but easier to use. 
- `"g"` is grams, gravitational acceleration is `"g0"`.
- `"kn"` is knots, kilonewtons are `"kN"`. Case sensitive.
- `"ms"` is milliseconds, velocity is `"m/s"`.
- Users always use diameters, while the physics always uses radii. This conversion also happens in the SI conversion fields via `field_registry.steady_schema_keys()`. 
- Some physical inputs have defaults, for example Fuel grain density at 900 kg/m³. This information is kept in `src/common/static_data/default_inputs.jsonc`. 

---

## 3. Testing suite

There are quite a few backend tests in `tests\`. Running these often while making changes to the backend is recommended. You can run them via `python -m tests.backend_tests`. 

Each test is a config in `tests/steady_configs` or `tests/unsteady_configs` whose metadata names the expected outcome (`success`, `engine_abort`, `validation_error`, ...) and a set of checks on the results file (`value_within`, `value_between`, `value_equals`, `reaches_phases`, ...). Checks too specific to write as data are functions in `tests/test_helpers/backend_tests_helpers.py` named by `custom_check`, such as the tank's mass and energy books (`check_tank_conservation`) or the launch rail and gravity (`check_trajectory_physics`). 

The `backend_tests` function comes with several options:
- `steady_tests_only=True` or `unsteady_tests_only=True` to run only the steady or unsteady tests,
- `only:[str]`to run only some specific tests,
- `timeout:[int]` to abort remaining tests after int seconds have passed, 
- `reports=True` to generate a report of all the tests you ran. 

---

## 4. Backend: Steady

### 4.1 Simulation types

- `hotfire`: one operating point, straight through the algebra.
- `fuel_mass_convergence`: iterate fuel mass until the predicted apogee lands within tolerance of `target_apogee`.
- `parametric_study`: sweep combinations of inputs and record the outputs.

### 4.2 Config 

Top level: `metadata`, `simulation_settings`, `rocket_inputs`, and for sweeps `parametric_study_inputs`.

`rocket_inputs` is split into three blocks: one baso block needed for every simulation type, one "kinematics" block needed by convergence and parametric, and one "hotfire" block needed only by hotfire simulations. The reason for the distinction is that hotfires take in a specified fuel mass and do not run any flight calculations, while convergence and parametric iterate toward the correct fuel mass given a target apogee, hence they have no need for a fuel mass input. 

`output_units` in `simulation_settings` picks the unit system the output JSON uses. Test configs use `"SI"` so the checks can compare against fixed numbers.

### 4.3 Flow

`steady_main.run_steady()` --> 
`variable_initialization` unpacks and converts --> 
`simulation_engine` runs the chosen loop --> 
`prop_calculations` supplies thrust, Isp and chamber conditions (via PROPEP interpolation) --> 
`kinematics` flies the 2-DOF trajectory --> 
results written to `user_data/simulation_results/steady/<name>.json`.

Sweeps go through `parametric_study.py`, which drives the same engine once per combination and collects the results into a grid.

---

## 5. Backend: Unsteady

The paper describing the unsteady model (its equations, assumptions and validation) is the reference for the physics; this section covers how the code is laid out.

### 5.1 The six control volumes

| CV | Models available | Code |
|---|---|---|
| CV1 tank | `saturated_equilibrium`, `joel_polytropic` | `physics/CVs/CV1_tank.py` |
| CV2 valve | `smoothstep`, `instant`; `linear`, `sigmoid` (backend only, v1.6.14) | `CV2_valve.py` |
| CV3 injector | `SPI`, `NHNE` | `CV3_injector.py` |
| CV4 chamber | `0D_quasi_steady` | `CV4_chamber.py` |
| CV5 nozzle | `1D_frozen` | `CV5_nozzle.py` |
| CV6 trajectory | `2dof`, `joel_1dof`, `static_fire` | `CV6_trajectory.py` |

Each CV block in the config carries a `"model"` string plus that model's inputs. The UI shows only the fields the selected model actually uses. Some inputs and models stay in the backend but not the form (`field_registry.UI_HIDDEN_FIELDS` and `UI_HIDDEN_MODELS`, v1.6.14): the ullage volume fraction, which a preset loads into the ullage factor as f/(1 − f), and the linear and sigmoid valves, which the menu shows only when a loaded preset uses one.

The simulation setting `physics_model` (v1.6.7) overrides the blocks' models: `"two_phase_equilibrium"` and `"polytropic_incompressible"` (named `"leo"` and `"joel"` until v1.6.17; `config.LEGACY_PHYSICS_MODELS` runs those names, with an advisory, and the UI loads them as the new ones) set every CV from `config.PHYSICS_MODELS` (the static-fire trajectory model is kept, since it is a test mode rather than physics) and pick the N2O table; `"custom"` (the default, and what configs written before v1.6.7 get) runs each block's own model. `config.apply_physics_model()` does this before validation, so the UI's checks see it too. Polytropic incompressible, Jean-Philyppe's model, has the polytropic tank, the instant valve and `SPI` (until v1.6.17 `joel_SPI`, the same SPI code restricted to a constant feed loss). Since v1.6.14 his chamber and nozzle are `0D_quasi_steady` and `1D_frozen`: `config.PHYSICS_MODEL_DEFAULTS` gives them his ideal values (c* efficiency 1, divergence half-angle 0, nozzle efficiency 1) wherever the config leaves them blank, and the UI starts those locked fields there. A value the config gives is used. Configs naming the old `joel_quasi_steady` and `joel_frozen` still run (`config.LEGACY_MODELS`, with those defaults and an advisory), and so do configs naming `joel_SPI` (as `SPI`, v1.6.17). Joel's flight and the static fire have no rail buttons, so `compute_rocket_variables()` gives the button height 0. Events and warnings are the same for every physics model (v1.6.9), so model differences live in the physics functions. His flight is a model of its own (v1.6.8): `joel_1dof` keeps the rocket on the launch line until apogee, descends vertically, flies the dry mass once the engine is off, and has no drag curve or launch-day temperature (hence the standard atmosphere). Its optional rail only sets where `event_rail_departure` reads the speed. Joel's tank switches to his polytropic vapor phase when the liquid is gone. The reference run is his saved MATLAB result for the Athos design (`resources/Joel matlab version/.../results/unsteady/design.mat`), which the Joel_Athos preset and test 124 reproduce; on his own PROPEP table the code matches it to within 0.1% (`Claude change log/tools/propep_check.py`). His burn ends at fuel burnout, so compare his burn time with the end of phase 4, not the end of the purge.

The tank is integrated in total moles and internal energy (n_T, U_T); `N2O_properties.flash()` turns those into the saturated state. The state vector has 10 entries: `n_T, U_T, r_f, m_o, m_f, p_C, sx_R, sy_R, vx_R, vy_R`.

### 5.2 Phases

| Phase | Name | Ends when |
|---|---|---|
| `phase_1` | Ignition | chamber 5 bar above ambient (to 2); no ignition in the time budget is `ignition_failed` |
| `phase_2` | Liquid blowdown | the liquid level reaches the outlet (to 3) |
| `phase_3` | Liquid-vapor blend | the blend weight reaches 0.99, or with Joel's tank the liquid is gone (to 4) |
| `phase_4` | Vapor blowdown | the chamber falls to 1.05 × ambient or the thrust below 2% of the weight (to 6) |
| `phase_5` | Purge | the fuel grain burned through after the middle of the blend; ends like phase 4 |
| `phase_6` | Coast | apogee (to 7), or landing |
| `phase_7` | Drogue descent | main deployment height (to 8), or landing. An apogee at or below the main's height goes straight to 8 (v1.6.16, `main_at_apogee` caution) |
| `phase_8` | Main descent | landing |

A fuel burnout while the outlet still draws mostly liquid is a liquid quench and ends the run. So does a rocket that comes back down to the ground while the engine fires (`ground_impact`). An apogee during the burn (phases 1 to 5) ends the burn there and goes to phase 7 (8 if apogee is at or below the main's height) with the `apogee_during_burn` caution; before v1.6.12 it ended the run (`apogee_abort`). A static fire ends (`static_fire_complete`) where a flight would enter phase 6.

`phase_runner.py` steps the solver phase by phase. `transitions.py` holds the event functions and their handlers, a registry of which events each phase watches, and the terminal states; `registry.py` maps a phase to the CV functions active during it; `rhs.evaluate()` runs those CVs for one instant and is what the integrator, the logger and the events all call, so what gets logged is exactly what was integrated. The integration is scipy's LSODA. Leaving the launch rail is the one non-terminal event: its handler only records the time and speed (`History.records`), and CV6 switches its equations by itself from the rail position in the state.

### 5.3 Static data

| File | What it is |
|---|---|
| `static_data/N2O_tables/lemmon_span.json`, `perry.json` | Saturated N2O properties on a 0.05 K grid (cubic Hermite interpolation). The simulation setting `N2O_properties` picks one; Lemmon-Span is the default and two-phase equilibrium's, Perry is polytropic incompressible's. |
| `static_data/CEA_table.json` | Chamber temperature, molar mass, γ, frozen γ and c* over O/F and pressure. Regenerate with `python src/backend/unsteady/physics/CEA/NASA_CEA.py` (needs rocketcea); it checks the frozen γ at O/F 7, 25 bar before writing anything. |
| `static_data/input_schema.jsonc` | The inputs of every model (section 2.0). |
| `static_data/default_simulation_settings.jsonc` | Solver tolerances, phase time budgets, burn-end thresholds, `physics_model`, `N2O_properties` and the launch-capability warning limits. A config's `simulation_settings_override` overrides any of them. |

**Drag curves (v1.6.14).** A config's `rocket_drag_curve` holds the curve itself, `{"name": ..., "points": [[Mach, C_d motor off, C_d motor on], ...]}` (a row of two numbers uses one drag coefficient for both), checked by `CV6_trajectory.drag_curve_arrays()`. It is used as given; without one, `CV6_trajectory.drag_coefficient()` scales `rocket_drag_coefficient` by `drag_mach_shape()` (v1.6.11, Lee & Aldredge 2015 with R_d = 0.40), except in `joel_1dof`. `CV6_trajectory.read_drag_curve_file(path)` makes a curve from a CSV: a table (Mach, then one or two drag columns, header optional; OpenRocket's Mach/AoA/Cd lookup tables keep their smallest angle of attack) or an OpenRocket simulation export (recognised by its Time column; the climb to apogee from Altitude, Vertical velocity or the APOGEE event, averaged in Mach bins of 0.02, motor on and off apart when Thrust is exported). The UI keeps every import in `user_data/drag_curves` (`backend_bridge.import_drag_curve()`, `save_drag_curve()`), which the dropdown lists; `tests/drag_curve_files` holds the importer's test files (test 129; v1.6.15: a flight export with no way to find apogee, and a table with a C_d at or below 0, are refused with the reason).

### 5.4 Warnings

`engine/warnings.py` has two halves. `warn_initialization_limits()` checks the inputs before anything integrates: ullage fraction bounds, fuel grain length, port radius, geometric possibility, regression coefficients. Runtime warnings come at phase transitions (`TRANSITION_WARNINGS_REGISTRY`: the thrust-floor cutoff, a fuel burnout, an apogee during the burn, an apogee at or below the main's height) and at the end (CEA and N2O table excursions, more than 1% of the impulse from outside the CEA range the program was tested over, launch capability, a rail departure under 30 m/s). Each entry has a severity of `critical`, `caution` or `advisory` and a message. Inputs that can't be run at all are refused earlier, by `config.py` (section 2.0).

### 5.5 Output

`objects.export()` writes `user_data/simulation_results/unsteady/<name>/sim_data.json`, optionally with `run_report.pdf` and a `graphs/` folder of PNGs. The JSON carries `metadata` (terminal state, version), `static` (inputs as the physics saw them, in SI and with radii), `performance` (overall and per-phase), `event_log`, `warnings` and the full time series. Every key in `metadata`, `performance` and `static` needs an `OutputSpec` in `src/common/output_registry.py`, which gives it its label, unit category and help text; the tests check that the two agree.

---

