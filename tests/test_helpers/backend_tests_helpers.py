from __future__ import annotations

import contextlib
import ctypes
import io
import json
import math
import shutil
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from src.common import output_registry as _outputs
from typing import Any, Callable, Iterable, Optional

import json5

from rich.console import Console
from rich.table import Table


# tests declare which of these they expect
EXPECTED_OUTPUTS = (
    "success", # ran to completion without raising
    "engine_abort", # ran without raising, but ended in a terminal abort state
    "config_error", # the file is missing, malformed, or has a bad unit
    "validation_error", # parsed fine, but the schema/alternate-field rules rejected it
    "physics_error", # died inside the simulation itself
    "solver_stalled", # SolverStalledError: the operating point isn't integrable
    "timeout", # outlived its time budget (see run_with_timeout)
)

# a KeyError or ValueError coming out of one of these is a validation problem; 
# the same exception type raised anywhere else is a physics problem
_VALIDATION_MODULES = (
    "variable_initialization.py",
    "config.py",
    "input_schema",
)

################################################################################################################
# test context
@dataclass
class TestContext:
    """
    everything known about one test, before and after it runs
    """
    config_path: Path
    kind: str # "steady" or "unsteady"
    config: dict = field(default_factory=dict)
    metadata: dict = field(default_factory=dict)

    # populated post run
    outcome: str = "" # one of EXPECTED_OUTPUTS
    exception: Optional[BaseException] = None
    traceback_text: str = ""
    stdout: str = ""
    elapsed_s: float = 0.0
    result_path: Optional[Path] = None # the JSON the backend wrote
    result: dict = field(default_factory=dict)
    check_results: list = field(default_factory=list) # (name, passed, message)

    @property
    def name(self) -> str:
        return self.config_path.stem

    @property
    def expected(self) -> str:
        return str(self.metadata.get("expected_output") or "success").strip()

    # output dir path
    @property
    def output_dir(self) -> Optional[Path]:
        return self.result_path.parent if self.result_path else None

    # what gets deleted on cleanup
    @property
    def artifact_root(self) -> Optional[Path]:
        if not self.result_path:
            return None
        return self.result_path.parent if self.kind == "unsteady" else self.result_path

    # used to identify different conversion/param/hotfire tests for steady
    @property
    def sim_type(self) -> str:
        if self.kind == "unsteady":
            return "unsteady"
        return str(self.config.get("simulation_settings", {}).get("simulation_type", "unknown"))

    @property
    def passed(self) -> bool:
        if self.outcome != self.expected:
            return False
        return all(ok for _, ok, _ in self.check_results)

    def failure_reason(self) -> str:
        if self.outcome != self.expected:
            return f"expected {self.expected}, got {self.outcome}"
        bad = [f"{n}: {m}" for n, ok, m in self.check_results if not ok]
        return "; ".join(bad) if bad else ""


# discovery and loading
def discover_configs(configs_dir: Path, only: Any = None) -> list[Path]:
    """
    every .jsonc under 'configs_dir', sorted, optionally filtered.
    'only' may be None (everything), a string, or a list of strings. 
    """
    configs_dir = Path(configs_dir)
    if not configs_dir.is_dir():
        return []
    paths = sorted(configs_dir.glob("*.jsonc"))
    if only is None:
        return paths
    patterns = [only] if isinstance(only, str) else list(only)
    patterns = [str(p).lower() for p in patterns]
    return [p for p in paths if any(pat in p.name.lower() for pat in patterns)]


def load_test_config(path: Path) -> tuple[dict, dict]:
    """
    Parse a test config and dig out its metadata
    """
    with open(path, "r", encoding="utf-8") as f:
        cfg = json5.load(f)
    metadata = cfg.get("metadata")
    if metadata is None:
        metadata = cfg.get("config", {}).get("metadata", {})
    return cfg, (metadata or {})


# Stdout capture
@contextlib.contextmanager
def capture_stdout():
    """
    Swallow everything the backend prints and hand it back as a string
    """
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(buffer):
        yield buffer

############################################################################################################
# Timeout
# python normally gives no way to stop a function that's already running
# uses worker thread + an asynchronously injected exception to expose PyThreadState_SetAsyncExc
class TestTimeout(Exception):
    """raised inside a worker thread that outlived its time budget"""


def _raise_in_thread(thread_ident: int, exc_type: type) -> bool:
    """
    schedule 'exc_type' to be raised inside the thread with this id
    
    returns True if exactly one thread was targeted
    """
    affected = ctypes.pythonapi.PyThreadState_SetAsyncExc(
        ctypes.c_ulong(thread_ident), ctypes.py_object(exc_type)
    )
    if affected > 1:
        ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(thread_ident), None)
        return False
    return affected == 1


def run_with_timeout(fn: Callable[[], Any], timeout_s: Optional[float],
                     grace_s: float = 5.0) -> tuple[Any, Optional[BaseException]]:
    """
    run 'fn()' with a wall-clock budget, returns (result, exception)

    'timeout_s=None' disables the budget and simply runs fn() in a thread.
    """
    box: dict[str, Any] = {"result": None, "exc": None}

    def _worker():
        try:
            box["result"] = fn()
        except BaseException as exc:
            box["exc"] = exc

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()
    thread.join(timeout_s)

    if thread.is_alive():
        _raise_in_thread(thread.ident, TestTimeout)
        thread.join(grace_s)
        if box["exc"] is None:
            box["exc"] = TestTimeout(
                f"exceeded the {timeout_s}s budget"
                + ("" if not thread.is_alive() else
                   " and did not stop when asked (likely parked inside compiled code)")
            )

    return box["result"], box["exc"]


###################################################################################
# Outcome classification

def classify_exception(exc: Optional[BaseException]) -> str:
    """
    map whatever the backend raised onto one entry in EXPECTED_OUTPUTS
    """
    if exc is None:
        return "success"
    if isinstance(exc, TestTimeout):
        return "timeout"
    if type(exc).__name__ == "SolverStalledError":
        return "solver_stalled"
    if isinstance(exc, (FileNotFoundError, json.JSONDecodeError)):
        return "config_error"

    # which file raised? go to the deepest frame, then back out
    frames = []
    tb = exc.__traceback__
    while tb is not None:
        frames.append(Path(tb.tb_frame.f_code.co_filename).name)
        tb = tb.tb_next
    deepest = frames[-1] if frames else ""

    # an unknown unit or an unparseable pair comes out of the conversion layer, which is a problem with the config file rather than with the physics
    if deepest == "variable_conversions.py":
        return "config_error"
    if any(m in f for f in frames[-3:] for m in _VALIDATION_MODULES):
        return "validation_error"
    if isinstance(exc, (KeyError, ValueError, TypeError)):
        return "physics_error"
    return "physics_error"

#################################################################################
# Checks

def _resolve(data: Any, dotted: str) -> tuple[bool, Any]:
    """
    walk a dotted path into nested dicts/lists
    "performance.overall.apogee_agl" or "data.time.0"
    returns (found, value)
    """
    current = data
    for part in dotted.split("."):
        if isinstance(current, dict):
            if part not in current:
                # A results key may be written under its current name or, in an
                # older file, a pre-1.6 spelling. Let the output registry decide
                # whether this segment is one of those before giving up, so an
                # assertion path outlives a rename.
                actual = _outputs.key_in(current, part)
                if actual is None:
                    return False, None
                part = actual
            current = current[part]
        elif isinstance(current, (list, tuple)):
            try:
                current = current[int(part)]
            except (ValueError, IndexError):
                return False, None
        else:
            return False, None
    return True, current


def check_files_exist(ctx: TestContext, rel_paths: Iterable[str]) -> tuple[bool, str]:
    """
    every named path exists under the run's output directory
    """
    if ctx.output_dir is None:
        return False, "the run produced no output directory"
    missing = []
    for rel in rel_paths:
        wants_dir = str(rel).endswith("/")
        target = ctx.output_dir / str(rel).rstrip("/")
        if wants_dir:
            if not target.is_dir():
                missing.append(f"{rel} (not a directory)")
            elif not any(target.iterdir()):
                missing.append(f"{rel} (empty)")
        elif not target.exists():
            missing.append(str(rel))
    if missing:
        return False, "missing: " + ", ".join(missing)
    return True, f"all {len(list(rel_paths))} present"


def check_json_path_exists(ctx: TestContext, paths: Iterable[str]) -> tuple[bool, str]:
    """
    every dotted path resolves to something in the result JSON
    """
    missing = [p for p in paths if not _resolve(ctx.result, p)[0]]
    if missing:
        return False, "absent: " + ", ".join(missing)
    return True, "all present"


def check_value_within(ctx: TestContext, spec: dict) -> tuple[bool, str]:
    """
    {"path.to.value": [expected, tolerance]} <-- absolute tolerance
    """
    problems = []
    for dotted, (expected, tolerance) in spec.items():
        found, value = _resolve(ctx.result, dotted)
        if not found:
            problems.append(f"{dotted} absent")
        elif not isinstance(value, (int, float)):
            problems.append(f"{dotted} is {type(value).__name__}, not a number")
        elif math.isnan(value) or abs(value - expected) > tolerance:
            problems.append(f"{dotted}={value:.4g}, wanted {expected}±{tolerance}")
    return (not problems), "; ".join(problems) or "all within tolerance"


def check_value_equals(ctx: TestContext, spec: dict) -> tuple[bool, str]:
    """
    {"path.to.value": expected} <-- exact match

    For booleans and strings, where value_within makes no sense. Compares with
    == rather than `is`, so JSON true/false and Python True/False agree, but
    guards the bool/number case: in Python False == 0 is true, and a test
    asserting a flag is false shouldn't silently accept a zero.
    """
    problems = []
    for dotted, expected in spec.items():
        found, value = _resolve(ctx.result, dotted)
        if not found:
            problems.append(f"{dotted} absent")
        elif isinstance(expected, bool) != isinstance(value, bool):
            problems.append(f"{dotted} is {type(value).__name__} "
                            f"({value!r}), wanted {type(expected).__name__} "
                            f"{expected!r}")
        elif value != expected:
            problems.append(f"{dotted}={value!r}, wanted {expected!r}")
    return (not problems), "; ".join(problems) or "all equal"


def check_value_between(ctx: TestContext, spec: dict) -> tuple[bool, str]:
    """
    {"path.to.value": [low, high]} <-- inclusive band
    """
    problems = []
    for dotted, (low, high) in spec.items():
        found, value = _resolve(ctx.result, dotted)
        if not found:
            problems.append(f"{dotted} absent")
        elif not isinstance(value, (int, float)):
            problems.append(f"{dotted} is {type(value).__name__}, not a number")
        elif math.isnan(value) or not (low <= value <= high):
            problems.append(f"{dotted}={value:.4g}, wanted {low}..{high}")
    return (not problems), "; ".join(problems) or "all in range"


def check_list_length(ctx: TestContext, spec: dict) -> tuple[bool, str]:
    """
    {"path.to.list": n} <-- the list has exactly n entries
    """
    problems = []
    for dotted, expected in spec.items():
        found, value = _resolve(ctx.result, dotted)
        if not found:
            problems.append(f"{dotted} absent")
        elif not hasattr(value, "__len__"):
            problems.append(f"{dotted} has no length")
        elif len(value) != expected:
            problems.append(f"{dotted} has {len(value)}, wanted {expected}")
    return (not problems), "; ".join(problems) or "lengths match"


def check_warnings_equal(ctx: TestContext, expected: Any) -> tuple[bool, str]:
    """
    the warnings block equals 'expected'
    mostly used with "disabled" to prove metadata.warnings=false took effect
    """
    actual = ctx.result.get("warnings")
    if actual == expected:
        return True, "matches"
    shown = list(actual)[:4] if isinstance(actual, dict) else actual
    return False, f"warnings is {shown!r}, wanted {expected!r}"


def check_reaches_phases(ctx: TestContext, phases: Iterable[str]) -> tuple[bool, str]:
    """
    every named phase appears in the phase series
    this is how you assert the sim got all the way to landing rather than stopping early at a phase cap
    """
    found, series = _resolve(ctx.result, "data.phase")
    if not found:
        return False, "data.phase absent"
    visited = set(series)
    missing = [p for p in phases if p not in visited]
    if missing:
        return False, f"never reached {', '.join(missing)} (visited {sorted(visited)})"
    return True, "all reached"


def check_no_nans_in(ctx: TestContext, series_names: Iterable[str]) -> tuple[bool, str]:
    """
    named time series contain no NaN or null entries
    export() writes NaN out as null, so we check for both
    """
    problems = []
    for name in series_names:
        found, series = _resolve(ctx.result, f"data.{name}")
        if not found:
            problems.append(f"{name} absent")
            continue
        bad = sum(1 for v in series
                  if v is None or (isinstance(v, float) and math.isnan(v)))
        if bad:
            problems.append(f"{name} has {bad}/{len(series)} null-or-NaN")
    return (not problems), "; ".join(problems) or "clean"


def check_custom(ctx: TestContext, func_name: str) -> tuple[bool, str]:
    """
    escape hatch: run a named function in this module

    for assertions that can't be expressed as data
    the function takes a TestContext and returns (passed, message)
    """
    fn = globals().get(func_name)
    if not callable(fn):
        return False, f"no function named {func_name!r} in backend_tests_helpers"
    try:
        return fn(ctx)
    except Exception as exc:                        # noqa: BLE001
        return False, f"{func_name} raised {type(exc).__name__}: {exc}"


######################################################################
# Custom checks
#
# named from a config as {"custom_check": "check_whatever"}
# write one whenever an assertion is too specific to express as data

def check_tank_conservation(ctx: TestContext) -> tuple[bool, str]:
    """
    v1.6.3: the tank keeps its mass, energy, volume and entropy books while the engine runs.
        mass     n_T drop = integral of the logged outflow             (trapezoid on logged steps: 1e-4)
        energy   U_T drop = integral of the logged enthalpy outflow    (1e-4)
        volume   n_l v_l + n_v v_v = V_T at every logged step          (1e-9)
        entropy  S_T drop = integral of the entropy carried out        (1e-4; S_T is never integrated, so this
                 tests the property table and the outflow enthalpy together; Lemmon-Span table only)
        isentrope  s_T constant while only mixture leaves              (1e-5; Lemmon-Span only)
    """
    import numpy as np
    from src.backend.unsteady.physics.N2O_properties import N2O_properties as N2O
    D, ri = ctx.result["data"], ctx.result["static"]["rocket_inputs"]
    arr = lambda k: np.array([np.nan if v is None else v for v in D[k]], dtype=float)
    phases = np.array(D["phase"])
    engine = np.where(np.isin(phases, ["phase_1", "phase_2", "phase_3", "phase_4", "phase_5"]))[0]
    sl = slice(engine[0], engine[-1] + 1)
    t, n_T, U_T, T_T, s_T = arr("time")[sl], arr("n_T")[sl], arr("U_T")[sl], arr("T_T")[sl], arr("s_T")[sl]
    n_dot_l, n_dot_mix, H_dot = arr("n_dot_ox_liquid")[sl], arr("n_dot_ox_mixture")[sl], arr("H_dot_ox")[sl]
    errors = {
        "mass": ((n_T[0] - n_T[-1]) - np.trapezoid(n_dot_l + n_dot_mix, t)) / n_T[0],
        "energy": ((U_T[0] - U_T[-1]) - np.trapezoid(H_dot, t)) / U_T[0],
        "volume": np.nanmax(np.abs(arr("n_l")[sl] * arr("v_l")[sl] + arr("n_v")[sl] * arr("v_v")[sl] - ri["tank_volume"])) / ri["tank_volume"],
    }
    limits = {"mass": 1e-4, "energy": 1e-4, "volume": 1e-9}
    if ri["N2O_properties"] == "lemmon_span":
        N2O.select_N2O_table("lemmon_span")
        s_l = np.array([N2O.get_N2O_property("s_l", T) for T in T_T])
        S = n_T * s_T
        errors["entropy"] = ((S[0] - S[-1]) - np.trapezoid(n_dot_l * s_l + n_dot_mix * s_T, t)) / S[0]
        limits["entropy"] = 1e-4
        mixture_only = np.isin(phases[sl], ["phase_4", "phase_5"])
        if mixture_only.any():
            errors["isentrope"] = (np.nanmax(s_T[mixture_only]) - np.nanmin(s_T[mixture_only])) / np.nanmean(s_T[mixture_only])
            limits["isentrope"] = 1e-5
    bad = [f"{k} {abs(v):.1e} > {limits[k]:.0e}" for k, v in errors.items() if not abs(v) <= limits[k]]
    summary = ", ".join(f"{k} {abs(v):.1e}" for k, v in errors.items())
    return (not bad), ("; ".join(bad) if bad else summary)


def check_trajectory_physics(ctx: TestContext) -> tuple[bool, str]:
    """
    v1.6.6: the launch rail, gravity and the gravity turn.
        rail       every logged point before departure lies on the rail line and moves along it   (1e-6 rad; the
                   integrator's absolute tolerance on the positions sets this in the first millimetres)
        departure  the recorded departure is where the travel along the rail reaches the guided length (1e-6 m)
        gravity    g_local = g_SL (r_E / (r_E + z))^2 at every logged step                           (1e-12)
        turn       off the rail and under thrust, the path angle from vertical never decreases
    """
    import math
    import numpy as np
    D, ri, perf = ctx.result["data"], ctx.result["static"]["rocket_inputs"], ctx.result["performance"]["overall"]
    arr = lambda k: np.array([np.nan if v is None else v for v in D[k]], dtype=float)
    t, sx, z, vx, vy = arr("time"), arr("sx_R"), arr("sy_R") - ri["launch_site_altitude_asl"], arr("vx_R"), arr("vy_R")
    theta, L = ri["rocket_launch_angle"], ri["rail_guided_length"]
    t_dep = perf["rail_departure_time"]
    on_rail = (t < t_dep) & (np.hypot(sx, z) > 1e-6)
    errors = {
        "rail": max(np.nanmax(np.abs(np.arctan2(sx[on_rail], z[on_rail]) - theta)),
                    np.nanmax(np.abs(np.arctan2(vx[on_rail], vy[on_rail]) - theta))),
        "gravity": np.nanmax(np.abs(arr("g_local") - 9.80665 * (6378000.0 / (6378000.0 + arr("sy_R"))) ** 2)),
    }
    # the logged step just after departure, interpolated back to the event, should sit at the guided length
    ell = sx * math.sin(theta) + z * math.cos(theta)
    errors["departure"] = abs(np.interp(t_dep, t, ell) - L) if ell[-1] > L else float("inf")
    limits = {"rail": 1e-6, "gravity": 1e-12, "departure": 0.05}
    F = arr("F_thrust")
    powered_off_rail = (t > t_dep) & (np.nan_to_num(F) > 0) & (vy > 0)
    gamma = np.arctan2(vx[powered_off_rail], vy[powered_off_rail])
    turn_ok = bool(np.all(np.diff(gamma) >= -1e-9))
    bad = [f"{k} {v:.1e} > {limits[k]:.0e}" for k, v in errors.items() if not v <= limits[k]]
    if not turn_ok:
        bad.append("path angle decreased under thrust off the rail")
    summary = ", ".join(f"{k} {v:.1e}" for k, v in errors.items()) + f", turn {math.degrees(gamma[0]):.2f} to {math.degrees(gamma[-1]):.2f} deg"
    return (not bad), ("; ".join(bad) if bad else summary)


def check_joel_model(ctx: TestContext) -> tuple[bool, str]:
    """
    v1.6.8: Joel's model as his thesis and MATLAB code run it.
        switch     his vapor phase starts when the liquid is gone: liquid share at the first phase-4 point (1e-6)
        n2o        no N2O-table warning (his vapor phase goes below the triple point without table lookups)
        line       until apogee every logged point lies on the launch line and moves along it (1e-6 rad), when the
                   flight model is his
        vertical   after apogee the horizontal velocity stays zero (1e-9 m/s)
        dry        once the engine is off the rocket flies at its dry mass (1e-12 kg)
    v1.6.9: the purge runs for every model, so phase 5 is no longer refused.
    v1.6.11:
        drag       his flight's drag coefficient is the constant input at every logged point (no Mach shape)
    v1.6.14:
        ideal      under his physics model with the c* efficiency, divergence and nozzle efficiency left blank, all three
                   are ideal (exactly 1)
    """
    import math
    import numpy as np
    D, ri = ctx.result["data"], ctx.result["static"]["rocket_inputs"]
    arr = lambda k: np.array([np.nan if v is None else v for v in D[k]], dtype=float)
    phase = D["phase"]
    problems, notes = [], []
    if "phase_4" in phase:
        i = phase.index("phase_4")
        share = abs(D["n_l"][i - 1]) * 0.0440128 / ri["tank_oxidizer_mass"]
        notes.append(f"switch {share:.1e}")
        if share > 1e-6:
            problems.append(f"liquid share {share:.2e} at the vapor switch")
    n2o = [k for k in (ctx.result.get("warnings", {}).get("triggered_warnings") or {}) if k.startswith("n2o_table")]
    if n2o:
        problems.append(f"N2O-table warnings {n2o}")
    ideal = {k: ri[k] for k in ("chamber_cstar_efficiency", "nozzle_divergence_factor", "nozzle_efficiency") if ri[k] != 1.0}
    if ideal:
        problems.append(f"not ideal: {ideal}")
    if ri["CV_models"]["CV6_trajectory"] == "joel_1dof":
        t, sx, z = arr("time"), arr("sx_R"), arr("sy_R") - ri["launch_site_altitude_asl"]
        vx, vy, m = arr("vx_R"), arr("vy_R"), arr("m_R")
        ph = np.array(phase)
        ascent = np.isin(ph, ["phase_1", "phase_2", "phase_3", "phase_4", "phase_5", "phase_6"])
        off_pad = ascent & (np.hypot(sx, z) > 1e-6)
        moving = ascent & (np.hypot(vx, vy) > 1e-3) # the velocity's direction is noise at the pad and at apogee
        theta = ri["rocket_launch_angle"]
        line = max(np.nanmax(np.abs(np.arctan2(sx[off_pad], z[off_pad]) - theta)),
                   np.nanmax(np.abs(np.arctan2(vx[moving], vy[moving]) - theta)))
        vertical = np.nanmax(np.abs(vx[np.isin(ph, ["phase_7", "phase_8"])]))
        dry = np.nanmax(np.abs(m[np.isin(ph, ["phase_6", "phase_7", "phase_8"])] - ri["rocket_dry_mass"]))
        drag = np.nanmax(np.abs(arr("C_d_rocket") - ri["rocket_drag_coefficient"]))
        notes.append(f"line {line:.1e} rad, vertical {vertical:.1e} m/s, dry {dry:.1e} kg, drag {drag:.1e}")
        if drag != 0.0:
            problems.append(f"drag coefficient off its constant by {drag:.2e}")
        if not line <= 1e-6:
            problems.append(f"left the launch line by {line:.2e} rad before apogee")
        if not vertical <= 1e-9:
            problems.append(f"horizontal velocity {vertical:.2e} m/s under the parachutes")
        if not dry <= 1e-12:
            problems.append(f"mass off the dry mass by {dry:.2e} kg after burnout")
    return (not problems), ("; ".join(problems) if problems else ", ".join(notes))


def check_drag_curve(ctx: TestContext) -> tuple[bool, str]:
    """
    v1.6.6: the logged rocket drag coefficient is the drag curve at the logged Mach number, from the motor-on column
    while there is thrust and the motor-off column otherwise (1e-12)
    """
    import numpy as np
    from src.backend.unsteady.physics.CVs.CV6_trajectory import drag_curve_arrays
    D, ri = ctx.result["data"], ctx.result["static"]["rocket_inputs"]
    arr = lambda k: np.array([np.nan if v is None else v for v in D[k]], dtype=float)
    mach, C_d, F = arr("mach_number"), arr("C_d_rocket"), np.nan_to_num(arr("F_thrust"))
    curve_mach, off, on = drag_curve_arrays(ri["rocket_drag_curve"])
    expected = np.where(F > 0, np.interp(mach, curve_mach, on), np.interp(mach, curve_mach, off))
    error = np.nanmax(np.abs(C_d - expected))
    return error <= 1e-12, f"max error {error:.1e}; C_d from {np.nanmin(C_d):.3f} to {np.nanmax(C_d):.3f} over Mach 0 to {np.nanmax(mach):.2f}"


def check_drag_import(ctx: TestContext) -> tuple[bool, str]:
    """
    v1.6.14: the drag-curve importer, on the files in tests/drag_curve_files.
        export     the synthetic OpenRocket export imports to exactly the config's inline curve, without the descent
                   (C_d 1.8 under the drogue), with the motor-on column below the motor-off one where both have data
        lookup     the lookup table keeps its zero angle-of-attack rows
        plain      a headerless two-column table uses one drag column for motor on and off
        semicolon  semicolons with decimal commas
    v1.6.15, refused with the reason:
        flight_without_altitude    a flight export with no Altitude, Vertical velocity or APOGEE event (the descent
                                   can't be left out)
        negative_drag_coefficient  a table row with C_d below 0 (used to be dropped without a word)
    and check_drag_curve on the run itself
    """
    from pathlib import Path
    from src.backend.unsteady.physics.CVs.CV6_trajectory import read_drag_curve_file
    folder = Path(__file__).resolve().parents[1] / "drag_curve_files"
    problems = []
    curve = read_drag_curve_file(folder / "openrocket_export_synthetic.csv")
    if curve != ctx.result["static"]["rocket_inputs"]["rocket_drag_curve"]:
        problems.append("export: import differs from the config's curve")
    if max(max(row[1:]) for row in curve["points"]) > 1.0:
        problems.append("export: the descent got in")
    if not all(on < off for _, off, on in curve["points"]):
        problems.append("export: motor-on drag not below motor-off")
    expected = {
        "openrocket_lookup_table": [[0.0, 0.25, 0.25], [0.5, 0.3, 0.3], [1.0, 0.35, 0.35]],
        "plain_two_columns": [[0.0, 0.5, 0.5], [0.5, 0.52, 0.52], [1.0, 0.7, 0.7], [1.5, 0.6, 0.6]],
        "semicolon_decimal_commas": [[0.0, 0.5, 0.45], [0.5, 0.52, 0.47], [1.0, 0.7, 0.64]],
    }
    for name, points in expected.items():
        got = read_drag_curve_file(folder / f"{name}.csv")["points"]
        if got != points:
            problems.append(f"{name}: {got}")
    for name, words in (("flight_without_altitude", "tick Altitude"), ("negative_drag_coefficient", "positive drag coefficients")):
        try:
            read_drag_curve_file(folder / f"{name}.csv")
            problems.append(f"{name}: accepted")
        except ValueError as exc:
            if words not in str(exc):
                problems.append(f"{name}: {exc}")
    ok, note = check_drag_curve(ctx)
    if not ok:
        problems.append(note)
    return (not problems), ("; ".join(problems) if problems else f"{len(curve['points'])} points from the export; {note}")


def check_main_at_apogee(ctx: TestContext) -> tuple[bool, str]:
    """
    v1.6.16: an apogee at or below the main's deployment height opens the main at apogee: no phase 7, the first
    phase 8 point is the highest point of the flight, and the apogee came after the burn (no apogee_during_burn)
    """
    data = ctx.result["data"]
    phases, heights = data["phase"], data["sy_R"]
    problems = []
    if "phase_7" in phases:
        problems.append("the drogue phase ran")
    first_main = phases.index("phase_8")
    if heights[first_main] < max(heights) - 1.0:
        problems.append(f"main opened at {heights[first_main]:.0f} m, apogee {max(heights):.0f} m")
    if "apogee_during_burn" in ctx.result["warnings"]["triggered_warnings"]:
        problems.append("apogee_during_burn fired")
    return (not problems), ("; ".join(problems) if problems else f"main opened at apogee, {max(heights):.0f} m above sea level")


def check_drag_shape(ctx: TestContext) -> tuple[bool, str]:
    """
    v1.6.11: without a drag curve, the logged rocket drag coefficient is the input times Lee & Aldredge's (2015) shape,
    C_d0 [1 + R_d f_d(M)] with R_d = 0.40, M1 = 1.2, M2 = 1.325, A0 = 0.75, written out here from the paper (1e-12
    relative), over Mach ranges that must cover all three pieces of f_d; Joel's flight keeps C_d0 exactly
    """
    import numpy as np
    D, ri = ctx.result["data"], ctx.result["static"]["rocket_inputs"]
    arr = lambda k: np.array([np.nan if v is None else v for v in D[k]], dtype=float)
    mach, C_d = arr("mach_number"), arr("C_d_rocket")
    C_d0 = ri["rocket_drag_coefficient"]
    if ri["CV_models"]["CV6_trajectory"] == "joel_1dof":
        error = np.nanmax(np.abs(C_d - C_d0))
        return error == 0.0, f"Joel's flight: C_d off its constant by {error:.1e}"
    A0, M1, M2, R_d = 0.75, 1.2, 1.325, 0.40
    A1 = (1 - A0) / (M1 - 1) ** 4
    A2 = 1 - A1 * (M2 - M1) ** 4
    f_d = np.where(mach <= 1, A0 * mach ** 6, np.where(mach <= M2, 1 - A1 * (mach - M1) ** 4, A2 / (mach + 1 - M2)))
    error = np.nanmax(np.abs(C_d / (C_d0 * (1 + R_d * f_d)) - 1))
    pieces = [int(np.sum(mach <= 1)), int(np.sum((mach > 1) & (mach <= M2))), int(np.sum(mach > M2))]
    ok = error <= 1e-12 and min(pieces) > 0
    return ok, f"max relative error {error:.1e}; points per piece (to M 1, to {M2}, beyond) {pieces}; C_d/C_d0 up to {np.nanmax(C_d) / C_d0:.3f} at Mach {mach[np.nanargmax(C_d)]:.2f}"


_PDF_MAGIC = b"%PDF-"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_MIN_PLOT_BYTES = 2000 # a real plot is tens of KB; anything this small is a stub


def check_graph_files_are_real(ctx: TestContext) -> tuple[bool, str]:
    """
    the run report PDF and graphs/*.png are rendered, not empty stubs.

    save_to_pdf used to write graphs.pdf, a bare stack of plots. It now writes
    the full run report, so the filename moved with it. The name is read from
    the report module so this check cannot drift away from it again.
    """
    if ctx.output_dir is None:
        return False, "the run produced no output directory"

    from src.common.unsteady_PDF_report import REPORT_FILENAME

    problems = []

    pdf = ctx.output_dir / REPORT_FILENAME
    if not pdf.exists():
        problems.append(f"{REPORT_FILENAME} missing")
    else:
        size = pdf.stat().st_size
        header = pdf.read_bytes()[:len(_PDF_MAGIC)]
        if header != _PDF_MAGIC:
            problems.append(f"{REPORT_FILENAME} does not start with {_PDF_MAGIC!r}")
        elif size < _MIN_PLOT_BYTES:
            problems.append(f"{REPORT_FILENAME} is only {size} bytes")

    png_dir = ctx.output_dir / "graphs"
    if not png_dir.is_dir():
        problems.append("graphs/ missing")
    else:
        pngs = sorted(png_dir.glob("*.png"))
        if not pngs:
            problems.append("graphs/ contains no .png files")
        else:
            bad = [p.name for p in pngs
                   if p.stat().st_size < _MIN_PLOT_BYTES
                   or p.read_bytes()[:len(_PNG_MAGIC)] != _PNG_MAGIC]
            if bad:
                problems.append(f"{len(bad)}/{len(pngs)} PNGs empty or malformed: "
                                + ", ".join(bad[:4]))

    if problems:
        return False, "; ".join(problems)
    return True, "report PDF and PNGs render with real content"


CHECKS: dict[str, Callable[..., tuple[bool, str]]] = {
    "files_exist":      check_files_exist,
    "json_path_exists": check_json_path_exists,
    "value_within":     check_value_within,
    "value_equals":     check_value_equals,
    "value_between":    check_value_between,
    "list_length":      check_list_length,
    "warnings_equal":   check_warnings_equal,
    "reaches_phases":   check_reaches_phases,
    "no_nans_in":       check_no_nans_in,
    "custom_check":     check_custom,
}


def run_checks(ctx: TestContext) -> list[tuple[str, bool, str]]:
    """
    run every check the config declares
    """
    checks = ctx.metadata.get("checks") or {}
    if not checks or not ctx.result: # v1.6.12: an aborted run's file is checked too, so a test can say which abort
        return []
    results = []
    for name, argument in checks.items():
        fn = CHECKS.get(name)
        if fn is None:
            results.append((name, False, f"unknown check {name!r}"))
            continue
        try:
            passed, message = fn(ctx, argument)
        except Exception as exc:                    # noqa: BLE001
            passed, message = False, f"check raised {type(exc).__name__}: {exc}"
        results.append((name, passed, message))
    return results


# running one test
def execute_test(config_path: Path, kind: str, runner: Callable,
                 output_dir: Path, timeout: Optional[float]) -> TestContext:
    """
    run one config end to end and return a fully-populated TestContext
    """
    ctx = TestContext(config_path=Path(config_path), kind=kind)
    try:
        ctx.config, ctx.metadata = load_test_config(ctx.config_path)
    except Exception as exc:                        # noqa: BLE001
        ctx.exception, ctx.outcome = exc, "config_error"
        return ctx

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    started = time.perf_counter()
    with capture_stdout() as buffer:
        result, exc = run_with_timeout(
            lambda: runner(ctx.config_path.name, ctx.config_path.parent, output_dir),
            timeout,
        )
    ctx.elapsed_s = time.perf_counter() - started
    ctx.stdout = buffer.getvalue()
    ctx.exception = exc
    ctx.outcome = classify_exception(exc)

    if exc is not None:
        import traceback
        ctx.traceback_text = "".join(
            traceback.format_exception(type(exc), exc, exc.__traceback__))
    elif result is not None:
        ctx.result_path = Path(result)
        try:
            with open(ctx.result_path, "r", encoding="utf-8") as f:
                ctx.result = json.load(f)
        except Exception as read_exc: # noqa: BLE001
            # run claimed success but reading results impossible
            ctx.outcome = "physics_error"
            ctx.exception = read_exc
        else:
            # Not raising is not the same as working. A liquid quench or a phase
            # timeout returns a perfectly readable file describing a motor that
            # destroyed itself, and until metadata carried this there was no way
            # for a config to assert that outcome or to notice it by accident.
            if not ctx.result.get("metadata", {}).get("completed_nominally", True):
                ctx.outcome = "engine_abort"

    ctx.check_results = run_checks(ctx)
    return ctx


def cleanup_output(ctx: TestContext) -> None:
    """
    delete what this test wrote
    """
    root = ctx.artifact_root
    if root is None or not root.exists():
        return
    try:
        shutil.rmtree(root) if root.is_dir() else root.unlink()
    except OSError:
        pass # a locked file shouldn't fail the suite


# reporting
_STATUS_STYLES = {True: ("PASS", "bold green"), False: ("FAIL", "bold red")}

_GROUP_LABELS = {
    "hotfire":               "steady / hotfire",
    "fuel_mass_convergence": "steady / convergence",
    "parametric_study":      "steady / parametric",
    "unsteady":              "unsteady",
}


def make_console() -> Console:
    return Console(highlight=False)


def print_section(console: Console, title: str, count: int) -> None:
    console.print()
    console.rule(f"[bold]{title}[/bold]  ({count} config{'s' if count != 1 else ''})")


def print_test_result(console: Console, ctx: TestContext) -> None:
    label, style = _STATUS_STYLES[ctx.passed]
    reason = ctx.failure_reason()
    console.print(
        f"  [{style}]{label:<4}[/{style}]  "
        f"{ctx.name:<44} "
        f"[dim]{ctx.outcome:<16}[/dim] "
        f"[dim]{ctx.elapsed_s:6.1f}s[/dim]"
        + (f"  [red]{reason}[/red]" if reason else "")
    )


def print_failure_detail(console: Console, ctx: TestContext) -> None:
    console.print()
    console.rule(f"[red]{ctx.name}[/red]", style="red")
    if ctx.metadata.get("simulation_description"):
        console.print(f"[dim]{ctx.metadata['simulation_description']}[/dim]")
    console.print(f"[red]{ctx.failure_reason()}[/red]")
    if ctx.traceback_text:
        console.print(ctx.traceback_text.rstrip(), style="dim")
    if ctx.stdout.strip():
        tail = ctx.stdout.strip().splitlines()[-25:]
        console.print("[dim]--- last 25 lines of backend output ---[/dim]")
        for line in tail:
            console.print(f"  [dim]{line}[/dim]")


def print_summary(console: Console, contexts: list[TestContext]) -> None:
    """
    passed/failed per group, then the overall tally
    """
    table = Table(title="Backend test summary", title_style="bold",
                  header_style="bold", show_edge=True)
    table.add_column("Group")
    table.add_column("Passed", justify="right")
    table.add_column("Failed", justify="right")
    table.add_column("Time", justify="right")

    for sim_type, label in _GROUP_LABELS.items():
        group = [c for c in contexts if c.sim_type == sim_type]
        if not group:
            continue
        passed = sum(1 for c in group if c.passed)
        failed = len(group) - passed
        table.add_row(label, str(passed),
                      f"[red]{failed}[/red]" if failed else "0",
                      f"{sum(c.elapsed_s for c in group):.1f}s")

    other = [c for c in contexts if c.sim_type not in _GROUP_LABELS]
    if other:
        passed = sum(1 for c in other if c.passed)
        table.add_row("other", str(passed),
                      f"[red]{len(other) - passed}[/red]" if len(other) - passed else "0",
                      f"{sum(c.elapsed_s for c in other):.1f}s")

    total_passed = sum(1 for c in contexts if c.passed)
    total_failed = len(contexts) - total_passed
    table.add_section()
    table.add_row("[bold]total[/bold]", f"[bold]{total_passed}[/bold]",
                  f"[bold red]{total_failed}[/bold red]" if total_failed else "[bold]0[/bold]",
                  f"[bold]{sum(c.elapsed_s for c in contexts):.1f}s[/bold]")

    console.print()
    console.print(table)


# =============================================================================
# Reports
# =============================================================================
#
# The console output above is for watching a run. This is for reading one
# afterwards, and for handing to someone else.
#
# The rendering lives in tests/report_builder.py and tests/report_renderers.py
# rather than here, because it's a few hundred lines of analysis and formatting
# that has nothing to do with deciding pass or fail. This is the entry point.

def write_reports(contexts, out_dir=None, *, stamp: str = "") -> dict:
    """
    write html / md / json reports for a finished batch
    
    lands in tests/reports/<YYYY-MM-DD---HH-MM-SS>/
    
    creates a pdf, md, and json version
    """
    from pathlib import Path as _Path
    from tests.test_helpers.report_renderers import write_reports as _write

    if out_dir is None:
        out_dir = _Path(__file__).resolve().parents[1] / "reports"
    return _write(contexts, out_dir, stamp=stamp)
