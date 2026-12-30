"""
The one module allowed to touch the backend.

Everything else in the UI goes through here.  That keeps the seam narrow: if
the backend moves, only this file changes, and the pages above it can be
restructured freely as long as this interface holds.

WHAT IT PROVIDES
----------------
  path helpers        where presets, results and user data live
  load_jsonc/save     reading and writing config files
  validators          human-readable error lists for a config dict
  preflight_*         input-range warnings, before committing to a run
  run_steady/unsteady the actual invocation
  run listing         enumerating and naming saved results

WHY IT'S SMALLER THAN IT USED TO BE
-----------------------------------
The previous version carried a `_reconcile_backend_output` step that ran a
simulation, scanned two directories, and moved whatever appeared from the
bundled tree into the writable one.  That existed because the backend picked
its own output location by walking up from its __file__, which in a frozen
build landed inside the exe's resources rather than in %APPDATA%.

Both run_steady and run_unsteady now take an explicit `output_dir_filepath` and
return the path they wrote.  So we hand them the writable directory and use
what they give back.  The whole reconciliation dance is gone.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

from src.common.version import VERSION


# =============================================================================
# Roots
# =============================================================================
#
# Two of them, and the difference matters in a frozen build:
#
#   project_root()  WRITABLE.  Presets, results, settings.  Source mode: the
#                   git checkout.  Frozen: a per-user application-data folder,
#                   because the install directory may be read-only.
#
#   bundled_root()  READ-ONLY.  Default settings, example configs, images.
#                   Source mode: the same checkout.  Frozen: sys._MEIPASS,
#                   where PyInstaller unpacked the bundle.
#
# On first frozen launch the writable root is seeded from the bundled one, so
# "Load preset" and "Reset to defaults" find something.

def _is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _per_user_data_dir() -> Path:
    """Platform-appropriate writable per-user directory."""
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData/Roaming")
        return Path(base) / "MRT-Steady-Unsteady"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "MRT-Steady-Unsteady"
    xdg = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(xdg) / "MRT-Steady-Unsteady"


def _source_layout_root() -> Path:
    """Root of the git checkout, found by walking up for user_data/."""
    here = Path(__file__).resolve()
    for candidate in [here.parent, *here.parents]:
        if (candidate / "user_data").exists():
            return candidate
    # src/ui/app/backend_bridge.py -> repo root
    return here.parents[3]


_seeded = False


# A writable root seeded under an older stamp gets its examples refreshed on
# next launch, and the stamp is the app version, so every release refreshes
# them.
#
# This exists because the examples are TEMPLATES, not user documents. Seeding
# them only when absent meant an upgraded install kept the examples from
# whatever version first ran, so a config written against the old schema
# survived into a build that no longer understood it — which surfaced as
# "not an unsteady config, no rocket inputs block found" and
# "ValueError: Unknown unit: 'n'" in the exe, and never in source mode, where
# the checkout's own files are read directly.
#
# It was a hand-written string, and that is exactly how it failed: the string
# said 1.5 for the whole of v1.6, through the release that changed the
# regression coefficient from [0.000132, "."] to [0.132, mm/s]. Every install
# kept the old example, read the old number as millimetres, and ran the engine
# at a thousandth of the intended regression rate. Tying it to VERSION means
# the person who ships a release cannot forget the examples went with it.
SEED_STAMP = VERSION
_STAMP_FILE = "user_data/.seeded"


def _seed_writable_root(root: Path) -> None:
    """Populate the writable root from the bundle, refreshing stale examples.

    Idempotent, and never fatal: a failure here costs the user their example
    presets, not the ability to run the app.
    """
    global _seeded
    if _seeded:
        return
    _seeded = True

    import shutil
    src_root = Path(getattr(sys, "_MEIPASS", str(root)))

    for sub in (
        "user_data",
        "user_data/simulation_configs/steady",
        "user_data/simulation_configs/unsteady",
        "user_data/simulation_configs/ui_configs",
        "user_data/simulation_results/steady",
        "user_data/simulation_results/unsteady",
    ):
        (root / sub).mkdir(parents=True, exist_ok=True)

    stamp_path = root / _STAMP_FILE
    try:
        stale = stamp_path.read_text(encoding="utf-8").strip() != SEED_STAMP
    except OSError:
        stale = True                            # never seeded, or unreadable

    seeds = [
        "user_data/default_ui_settings.json",
        "user_data/simulation_configs/steady/steady_example.jsonc",
        "user_data/simulation_configs/steady/steady_parametric_example.jsonc",
        "user_data/simulation_configs/unsteady/unsteady_example.jsonc",
        "user_data/simulation_configs/unsteady/Joel_Athos.jsonc",   # v1.7; also in build.spec's seed_files
        # The UI failure-path configs. They ship with the exe so the checklist
        # can be walked against a real build, which is where the bugs they
        # exist to catch actually live.
        "user_data/simulation_configs/ui_configs/ui_01_steady_missing_field.jsonc",
        "user_data/simulation_configs/ui_configs/ui_02_steady_both_alternates.jsonc",
        "user_data/simulation_configs/ui_configs/ui_03_steady_neither_alternate.jsonc",
        "user_data/simulation_configs/ui_configs/ui_04_steady_unknown_unit.jsonc",
        "user_data/simulation_configs/ui_configs/ui_05_unsteady_missing_field.jsonc",
        "user_data/simulation_configs/ui_configs/ui_06_unsteady_both_alternates.jsonc",
        "user_data/simulation_configs/ui_configs/ui_07_unsteady_preflight_warnings.jsonc",
        "user_data/simulation_configs/ui_configs/ui_08_unsteady_preflight_critical.jsonc",
        "user_data/simulation_configs/ui_configs/ui_09_unsteady_instant_valve.jsonc",
    ]
    for rel in seeds:
        src, dst = src_root / rel, root / rel
        if not src.exists():
            continue
        if dst.exists() and not stale:
            continue
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            if dst.exists():
                # Someone may have edited an example in place. Keep a copy
                # rather than silently discarding their work.
                shutil.copyfile(dst, dst.with_suffix(dst.suffix + ".bak"))
            shutil.copyfile(src, dst)
        except OSError:
            pass

    if stale:
        try:
            stamp_path.write_text(SEED_STAMP, encoding="utf-8")
        except OSError:
            pass


def project_root() -> Path:
    """The WRITABLE root.  Everything the user creates lives under here."""
    if _is_frozen():
        root = _per_user_data_dir()
        _seed_writable_root(root)
        return root
    return _source_layout_root()


def bundled_root() -> Path:
    """The READ-ONLY root holding bundled resources."""
    if _is_frozen():
        return Path(sys._MEIPASS)               # noqa: SLF001 - PyInstaller's API
    return _source_layout_root()


def steady_presets_dir() -> Path:
    return project_root() / "user_data" / "simulation_configs" / "steady"


def unsteady_presets_dir() -> Path:
    return project_root() / "user_data" / "simulation_configs" / "unsteady"


def steady_results_dir() -> Path:
    return project_root() / "user_data" / "simulation_results" / "steady"


def unsteady_results_dir() -> Path:
    return project_root() / "user_data" / "simulation_results" / "unsteady"


def assets_dir() -> Path:
    """Images and icons, which ship read-only inside the bundle."""
    return bundled_root() / "src" / "ui" / "assets"


# =============================================================================
# JSONC
# =============================================================================
#
# Configs are .jsonc: JSON plus // and /* */ comments, and occasionally a
# trailing comma. json5 handles all of it and is already a dependency; the
# regex fallback exists only so the UI still opens if json5 is missing.

def load_jsonc(path: Path) -> dict:
    """Read a commented JSON file."""
    text = Path(path).read_text(encoding="utf-8")
    try:
        import json5
        return json5.loads(text)
    except ImportError:
        stripped = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
        stripped = re.sub(r"//.*?$", "", stripped, flags=re.MULTILINE)
        stripped = re.sub(r",(\s*[}\]])", r"\1", stripped)
        return json.loads(stripped)


def save_jsonc(path: Path, data: dict) -> None:
    """Write a config.

    Comments are not preserved — the UI regenerates the file from the form, so
    there is nothing to preserve them from.  Hand-written presets keep their
    comments right up until someone saves over them from the app.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=4), encoding="utf-8")


def ui_test_configs_dir() -> Path:
    """The deliberately-broken configs that drive the UI bug checklist."""
    return project_root() / "user_data" / "simulation_configs" / "ui_configs"


def list_presets(kind: str) -> list[Path]:
    """Saved presets for "steady" or "unsteady", newest first.

    Includes the ui_configs/ test files, so the checklist can be walked from
    the normal Load preset dialog rather than by hunting through %APPDATA%.
    They're named ui_NN_<kind>_* and sort to the bottom by mtime anyway.
    """
    directory = steady_presets_dir() if kind == "steady" else unsteady_presets_dir()
    found = list(directory.glob("*.jsonc")) if directory.is_dir() else []

    ui_dir = ui_test_configs_dir()
    if ui_dir.is_dir():
        found += [p for p in ui_dir.glob(f"ui_*_{kind}_*.jsonc")]

    return sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)


# =============================================================================
# Validation
# =============================================================================
#
# These answer "would the backend accept this?" without running anything, so
# the user gets a list of problems instead of one exception at a time.
#
# Values arrive as [value, unit] pairs. "Filled" means the pair exists and its
# value is neither None nor "". That distinction carries real weight now: an
# unused alternate field is written [null, "m"], so the KEY is always present
# and only the value tells you whether the user filled it in.

def _is_filled(value: Any) -> bool:
    """True if a config entry actually carries a value."""
    if value is None:
        return False
    if isinstance(value, (list, tuple)):
        return len(value) > 0 and value[0] is not None and value[0] != ""
    return value != ""


def check_alternate_fields(values: dict, groups: list[tuple[str, ...]]) -> list[str]:
    """Enforce exactly-one-of for each group (two or more keys).  Returns error strings.

    More than one filled and none filled are both errors.  Zero counts as filled,
    so a zero ullage reaches the backend's range check and gets its reason from there.
    """
    from src.ui.app import field_registry as registry
    errors: list[str] = []
    for group in groups:
        # v1.6.14: by the labels the form shows, and without the inputs it doesn't show
        names = ", ".join(registry.label(k) for k in group if k not in registry.UI_HIDDEN_FIELDS)
        filled = [k for k in group if _is_filled(values.get(k))]
        if len(filled) == 0:
            errors.append(f"fill exactly one of: {names}")
        elif len(filled) > 1:
            errors.append(f"fill only one of: {names} ({', '.join(registry.label(k) for k in filled)} are filled)")
    return errors


def validate_steady_config(config: dict) -> list[str]:
    """Human-readable problems with a steady config.  Empty list means valid.

    Variables driven by a parametric sweep count as satisfied even though they
    have no static value, because the solver fills them in per point.
    """
    from src.ui.app import field_registry as registry

    errors: list[str] = []
    sim = config.get("simulation_settings") or {}
    inputs = config.get("rocket_inputs") or {}

    sim_type = (sim.get("simulation_type") or "").lower()
    if sim_type not in ("hotfire", "fuel_mass_convergence", "parametric_study"):
        errors.append(f"simulation_type must be hotfire, fuel_mass_convergence "
                      f"or parametric_study (got {sim_type!r})")

    sweep = sim.get("parametric_study_settings") or {}
    parametrized = set(sweep) if sim_type == "parametric_study" else set()

    schema = registry.steady_schema_keys()
    for key in schema.get("base_requirements", []):
        if key not in parametrized and not _is_filled(inputs.get(key)):
            errors.append(f"missing required: {registry.label(key)}")

    if sim_type in ("fuel_mass_convergence", "parametric_study"):
        for key in schema.get("kinematics_requirements", []):
            if key not in parametrized and not _is_filled(inputs.get(key)):
                errors.append(f"missing required: {registry.label(key)}")

    # Hotfire derives whichever alternate you leave out, but needs one of them.
    if sim_type == "hotfire":
        errors += check_alternate_fields(
            inputs, [("fuel_mass", "initial_internal_fuel_diameter")])

    if sim_type == "parametric_study":
        if not sweep:
            errors.append("a parametric study needs at least one swept variable")
        for name, spec in sweep.items():
            if not isinstance(spec, dict):
                errors.append(f"swept variable {name!r} must be an object")
                continue
            for bound in ("low_end", "high_end", "step_size"):
                if not _is_filled(spec.get(bound)):
                    errors.append(f"swept variable {name!r} is missing {bound}")

    return errors


# Alternate-field groups the unsteady form has to enforce, per CV: exactly one key of each group is filled.
# v1.6.4: read from the backend schema rather than kept by hand here.
from src.ui.app.field_registry import unsteady_schema_alternates as _unsteady_schema_alternates
UNSTEADY_ALTERNATES: dict[str, list[tuple[str, ...]]] = _unsteady_schema_alternates()

# Renamed unsteady keys, {CV: {old: new}}. Mirrors LEGACY_INPUT_KEYS in the backend's config.py, so an old preset
# fills the right field instead of silently losing its value. tank_ullage_fraction always held V_v/V_l.
UNSTEADY_LEGACY_KEYS: dict[str, dict[str, str]] = {
    "CV1_tank": {"tank_ullage_fraction": "tank_ullage_factor"},
}


def migrate_unsteady_inputs(cv_inputs: dict) -> dict:
    """Copy of an unsteady rocket_inputs block with legacy keys moved to their new names.

    A legacy key only moves if it is filled and the new key isn't; otherwise it is dropped and the new key wins.
    """
    migrated = {cv: (dict(block) if isinstance(block, dict) else block) for cv, block in (cv_inputs or {}).items()}
    for cv, renames in UNSTEADY_LEGACY_KEYS.items():
        block = migrated.get(cv)
        if not isinstance(block, dict):
            continue
        for old, new in renames.items():
            if old in block:
                value = block.pop(old)
                if _is_filled(value) and not _is_filled(block.get(new)):
                    block[new] = value
    return migrated


def validate_unsteady_config(config: dict) -> list[str]:
    """Human-readable problems with an unsteady config.  Empty list means valid.

    Which fields matter depends on the model each CV has selected, so this
    walks the backend schema rather than a list of its own.
    """
    from src.ui.app import field_registry as registry

    errors: list[str] = []
    block = config.get("config") or {}
    cv_inputs = block.get("rocket_inputs") or {}
    if not cv_inputs:
        return ["config is missing its rocket_inputs block"]

    schema = registry.unsteady_schema_keys()
    known_cvs = {cv for cv, _model in schema}

    for cv in sorted(known_cvs):
        cv_block = cv_inputs.get(cv)
        if not isinstance(cv_block, dict):
            errors.append(f"{cv} is missing")
            continue

        model = cv_block.get("model")
        if not model:
            errors.append(f"{cv} has no model selected")
            continue
        if (cv, model) not in schema:
            errors.append(f"{cv}: unknown model {model!r}")
            continue

        # v1.6.7: only the groups the selected model has (the drag pair is the 2-DOF model's, not the static fire's)
        model_keys = set(schema[(cv, model)])
        alternates = [pair for pair in UNSTEADY_ALTERNATES.get(cv, []) if set(pair) <= model_keys]
        in_a_pair = {k for pair in alternates for k in pair}
        # v1.6.5: optional inputs may stay blank; the backend fills in their defaults
        in_a_pair |= {k for group in registry.unsteady_schema_optional().get((cv, model), []) for k in group}

        for key in schema[(cv, model)]:
            if key in in_a_pair:
                continue                        # handled by the pair check
            if not _is_filled(cv_block.get(key)):
                errors.append(f"{cv}: missing {registry.label(key)}")

        for message in check_alternate_fields(cv_block, alternates):
            errors.append(f"{cv}: {message}")

    # v1.6.3: once the form is complete, the backend's own validator has the last word (value ranges such as the
    # ullage, grain and airframe checks), so the UI never accepts a config the run would refuse
    if not errors:
        from src.backend.unsteady.engine.config import validate_rocket_inputs
        # v1.6.7: with the overall physics model, so a config it can't run is caught here too
        physics_model = (config.get("simulation_settings_override") or {}).get("physics_model")
        try:
            validate_rocket_inputs(cv_inputs, physics_model=physics_model)
        except (KeyError, ValueError) as exc:
            errors.append(str(exc.args[0]) if exc.args else str(exc))

    return errors


# =============================================================================
# Preflight
# =============================================================================

def preflight_steady(rocket_inputs: dict) -> dict:
    """Input-range warnings for a steady config, keyed by warning ID."""
    from src.backend.common.preflight import preflight_steady as _preflight
    return _preflight(rocket_inputs)


def physics_models() -> dict[str, dict[str, str]]:
    """v1.6.7: {overall physics model: {CV: model}} for the models that set every CV ("custom" isn't one)"""
    from src.backend.unsteady.engine.config import PHYSICS_MODELS
    return PHYSICS_MODELS


def current_model_name(name):
    """v1.6.17: the current name of a CV model or physics model an older config uses (the backend's LEGACY_MODELS and
    LEGACY_PHYSICS_MODELS); any other name as it is"""
    from src.backend.unsteady.engine.config import LEGACY_MODELS, LEGACY_PHYSICS_MODELS
    return LEGACY_MODELS.get(name, LEGACY_PHYSICS_MODELS.get(name, name))


def physics_model_defaults() -> dict[str, dict[str, dict]]:
    """v1.6.14: {overall physics model: {CV: {key: default pair}}}, the inputs a physics model starts on (Joel's
    ideal c* efficiency and nozzle)"""
    from src.backend.unsteady.engine.config import PHYSICS_MODEL_DEFAULTS
    return PHYSICS_MODEL_DEFAULTS


# =============================================================================
# Drag curves (v1.6.14)
# =============================================================================
#
# Every curve the user imports is kept as a CSV in user_data/drag_curves, which is what the dropdown lists. A preset
# carries its own copy of the curve, so it runs anywhere; loading one puts its curve in the list too.

def drag_curves_dir() -> Path:
    return project_root() / "user_data" / "drag_curves"


def drag_curve_names() -> list[str]:
    folder = drag_curves_dir()
    return sorted(path.stem for path in folder.glob("*.csv")) if folder.is_dir() else []


def load_drag_curve(name: str) -> dict:
    """A curve from the list, {"name", "points"}; ValueError if the file is unreadable as a curve"""
    from src.backend.unsteady.physics.CVs.CV6_trajectory import read_drag_curve_file
    return read_drag_curve_file(drag_curves_dir() / f"{name}.csv")


def save_drag_curve(curve: dict, source: str = "") -> str:
    """Put a curve in the list and return its name there: its own, or with " (2)", " (3)"... added when a different
    curve already has it. A file with the same name and points is the same curve, so it is reused."""
    from src.backend.unsteady.physics.CVs.CV6_trajectory import drag_curve_arrays
    points = [[float(m), float(off), float(on)] for m, off, on in zip(*drag_curve_arrays(curve))]
    folder = drag_curves_dir()
    folder.mkdir(parents=True, exist_ok=True)
    base = re.sub(r'[<>:"/\\|?*]', "_", str(curve["name"])).strip() or "drag curve"
    name, copy = base, 2
    while (folder / f"{name}.csv").exists():
        try:
            if load_drag_curve(name)["points"] == points:
                return name
        except (OSError, ValueError):
            pass
        name, copy = f"{base} ({copy})", copy + 1
    lines = [f"# Drag curve for MRT Steady-Unsteady v{VERSION}" + (f", from {source}" if source else "")
             + f", {datetime.now():%Y-%m-%d}",
             "Mach,Cd_motor_off,Cd_motor_on"]
    lines += [",".join(repr(value) for value in row) for row in points] # repr reads back to the same float
    (folder / f"{name}.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return name


def import_drag_curve(path: Path) -> dict:
    """Read a CSV (an OpenRocket export or a Mach, Cd table), put it in the list, and return it under its list name"""
    from src.backend.unsteady.physics.CVs.CV6_trajectory import read_drag_curve_file
    curve = read_drag_curve_file(path)
    return {"name": save_drag_curve(curve, Path(path).name), "points": curve["points"]}


def preflight_unsteady(rocket_inputs: dict) -> dict:
    """Input-range warnings for an unsteady config, keyed by warning ID."""
    from src.backend.common.preflight import preflight_unsteady as _preflight
    return _preflight(rocket_inputs)


def worst_severity(warnings: dict) -> str | None:
    """The most serious severity in a warnings dict, or None if it's empty.

    Lets a caller decide how loudly to present the modal without knowing the
    severity ordering itself.
    """
    order = ("advisory", "caution", "critical")
    worst = None
    for entry in (warnings or {}).values():
        severity = (entry or {}).get("severity") if isinstance(entry, dict) else None
        if severity in order and (worst is None or order.index(severity) > order.index(worst)):
            worst = severity
    return worst


# =============================================================================
# Running
# =============================================================================
#
# Both simulators read their config from a FILE rather than a dict, so what's
# in the form has to be written somewhere before a run.
#
# It goes to a scratch file, every time, and never to the user's preset. An
# earlier version passed the loaded preset's path straight through, which was
# wrong twice over:
#
#   * The backend then read whatever was on disk, not what was in the form.
#     Loading steady_example, switching it to hotfire and clicking Run gave you
#     a fuel-mass convergence, because the file still said convergence. It only
#     appeared to work when auto-save happened to write the edits back first —
#     which is why it reproduced in the exe and not from source.
#   * Running a preset quietly rewrote it. Open steady_example, tweak a number,
#     run, and steady_example was now the tweaked version forever.
#
# Saving a preset is a separate, deliberate act. Running is not one.

def _config_to_file(config: dict, kind: str) -> tuple[str, Path]:
    """Write the config to a scratch directory. Returns (filename, directory).

    The caller deletes the directory when the run finishes.
    """
    tmp_dir = Path(tempfile.mkdtemp(prefix=f"mrt_{kind}_"))
    name = f"{kind}_run.jsonc"
    save_jsonc(tmp_dir / name, config)
    return name, tmp_dir


def run_steady(config: dict) -> Path:
    """Run a steady simulation.  Returns the path of the results JSON.

    Blocking and slow enough to matter, so callers run it on a worker thread.
    """
    from src.backend.steady.steady_main import run_steady as _run

    name, directory = _config_to_file(config, "steady")
    out_dir = steady_results_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        return Path(_run(name, directory, out_dir))
    finally:
        import shutil
        shutil.rmtree(directory, ignore_errors=True)


def run_unsteady(config: dict) -> Path:
    """Run an unsteady simulation.  Returns the path of the results JSON.

    Much slower than steady — tens of seconds to minutes — so this always
    belongs on a worker thread.
    """
    from src.backend.unsteady.engine.phase_runner import run_unsteady as _run

    name, directory = _config_to_file(config, "unsteady")
    out_dir = unsteady_results_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        return Path(_run(name, directory, out_dir))
    finally:
        import shutil
        shutil.rmtree(directory, ignore_errors=True)


# =============================================================================
# Saved runs
# =============================================================================
#
# The two simulators write different shapes: steady drops <name>.json straight
# into its results folder, unsteady creates <name>/ holding sim_data.json plus
# any graphs. The helpers below paper over that so the results browser can list
# both without caring.

# "sim_results.json" is what the engine wrote before the rename; accepted so
# older runs still show up.
_RUN_JSON_NAMES = ("sim_data.json", "sim_results.json")


def _run_json_in_dir(directory: Path) -> Path | None:
    for name in _RUN_JSON_NAMES:
        candidate = directory / name
        if candidate.exists():
            return candidate
    return None


def list_runs(kind: str) -> list[Path]:
    """Saved runs for "steady" or "unsteady", newest first.

    Entries are whatever represents the run: a .json file for steady, a
    directory for unsteady.  Pass them to run_json_path() and run_display_name()
    rather than interpreting them directly.
    """
    directory = steady_results_dir() if kind == "steady" else unsteady_results_dir()
    if not directory.is_dir():
        return []
    runs = [entry for entry in directory.iterdir()
            if (entry.is_dir() and _run_json_in_dir(entry) is not None)
            or (entry.is_file() and entry.suffix == ".json")]
    return sorted(runs, key=lambda p: p.stat().st_mtime, reverse=True)


def run_json_path(run: Path) -> Path | None:
    """The results JSON for a run, whichever layout it uses."""
    run = Path(run)
    if run.is_dir():
        return _run_json_in_dir(run)
    return run if run.exists() else None


def run_display_name(run: Path) -> str:
    """What to call a run in a list."""
    return Path(run).stem if Path(run).is_file() else Path(run).name


def run_timestamp(run: Path) -> datetime:
    """When a run was written, for sorting and for display."""
    return datetime.fromtimestamp(Path(run).stat().st_mtime)


def run_program_version(run: Path) -> str | None:
    """Which build wrote this run, or None for one written before we stamped it.

    Reads the head of the file rather than parsing it. Both programs put their
    metadata block near the top, and a parametric results file runs to
    megabytes: parsing one to read a five-character string would make clicking
    a row in the browser feel slow for no reason.
    """
    path = run_json_path(run)
    if path is None:
        return None
    try:
        with open(path, "r", encoding="utf-8") as handle:
            head = handle.read(64 * 1024)
    except OSError:
        return None
    match = re.search(r'"program_version"\s*:\s*"([^"]{1,32})"', head)
    return match.group(1) if match else None


def load_run(run: Path) -> dict:
    """Parse a saved run's results JSON (unsteady runs from before v1.6.3 get the current phase names)."""
    from src.common.phases import upgrade_phase_names
    path = run_json_path(run)
    if path is None:
        raise FileNotFoundError(f"No results JSON inside {run}")
    return upgrade_phase_names(json.loads(path.read_text(encoding="utf-8")))
