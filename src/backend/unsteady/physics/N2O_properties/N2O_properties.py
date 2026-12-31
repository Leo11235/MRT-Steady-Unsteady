"""
Saturated N2O properties, interpolated from a table on a uniform temperature grid.

Tables live in src/backend/unsteady/static_data/N2O_tables and are built by make_N2O_tables.py:
    lemmon_span: Lemmon & Span (2006) reference equation of state (default)
    perry: Perry's correlations with Joel's Appendix A table
The simulation setting "N2O_properties" picks one; select_N2O_table() loads it.

Columns, all in SI molar units, saturated liquid (_l) and vapor (_v) at temperature T:
    p               [Pa]           saturation pressure
    v_l, v_v        [m^3/mol]      molar volumes
    u_l, u_v        [J/mol]        molar internal energies
    h_l, h_v        [J/mol]        molar enthalpies
    s_l, s_v        [J/(mol K)]    molar entropies
    c_p_v, c_v_v    [J/(mol K)]    vapor heat capacities
    Z               [-]            vapor compressibility factor p v_v / (R T)

The values between the grid points are computed using a cubic Hermite curve with finite-difference slopes. Every property & 1st derivative is continuous in T, keeping the integrator happy. 

All temperatures in K. 
"""

import json
from pathlib import Path
from scipy.optimize import brentq

_TABLE_DIR = Path(__file__).resolve().parents[2] / "static_data" / "N2O_tables"
DEFAULT_TABLE = "lemmon_span"


class _SaturationTable:
    def __init__(self, name: str):
        with open(_TABLE_DIR / f"{name}.json", "r", encoding="utf-8") as f:
            raw = json.load(f)
        self.name = name
        self.source = raw["source"]
        self.T_min, self.T_step, self.n = raw["T_min"], raw["T_step"], raw["n_points"]
        self.T_max = self.T_min + (self.n - 1) * self.T_step
        self.columns = tuple(raw["columns"])
        self.values = raw["columns"]
        # slopes per grid step: central differences inside, one-sided at the ends
        self.slopes = {}
        for col, y in self.values.items():
            m = [0.5 * (y[i + 1] - y[i - 1]) for i in range(1, self.n - 1)]
            self.slopes[col] = [y[1] - y[0]] + m + [y[-1] - y[-2]]

    # grid interval and position in it for a temperature already inside the table
    def locate(self, T: float):
        s = (T - self.T_min) / self.T_step
        i = min(int(s), self.n - 2)
        return i, s - i

    def value(self, col: str, i: int, t: float) -> float:
        y, m = self.values[col], self.slopes[col]
        t2 = t * t
        t3 = t2 * t
        return ((2.0 * t3 - 3.0 * t2 + 1.0) * y[i] + (t3 - 2.0 * t2 + t) * m[i] + (3.0 * t2 - 2.0 * t3) * y[i + 1] + (t3 - t2) * m[i + 1])


_LOADED: dict[str, _SaturationTable] = {}
_active: _SaturationTable | None = None

def available_N2O_tables() -> list[str]:
    return sorted(p.stem for p in _TABLE_DIR.glob("*.json"))

# make 'name' (one of available_N2O_tables()) the table every lookup uses throughout the simulation
def select_N2O_table(name: str = DEFAULT_TABLE) -> None:
    global _active
    if name not in _LOADED:
        _LOADED[name] = _SaturationTable(name)
    _active = _LOADED[name]

def active_N2O_table() -> str:
    return _active.name

def get_N2O_table_bounds() -> tuple[float, float]:
    return (_active.T_min, _active.T_max)

# all columns of the active table at temp T
def saturated(T: float) -> dict:
    i, t = _active.locate(_clamp_temperature(T))
    return {col: _active.value(col, i, t) for col in _active.columns}

# get one specific column of the table at temp T
def get_N2O_property(property_name: str, T: float) -> float:
    i, t = _active.locate(_clamp_temperature(T))
    return _active.value(property_name, i, t)


def flash(v: float, u: float) -> tuple[float, float]:
    """
    Saturated state with mean molar volume v [m^3/mol] and mean molar internal energy u [J/mol]. 
    returns (T, x); the temperature at which the vapor fraction implied by the volume equals the one implied by the energy
        x = (v - v_l)/(v_v - v_l) = (u - u_l)/(u_v - u_l)
    The difference between the two grows monotonically with T, so the root is unique when the state is inside the dome
    A state outside the table is held at its edge and logged
    """
    tab = _active

    def x_volume_minus_x_energy(T):
        i, t = tab.locate(T)
        v_l, v_v = tab.value("v_l", i, t), tab.value("v_v", i, t)
        u_l, u_v = tab.value("u_l", i, t), tab.value("u_v", i, t)
        return (v - v_l) / (v_v - v_l) - (u - u_l) / (u_v - u_l)

    f_lo, f_hi = x_volume_minus_x_energy(tab.T_min), x_volume_minus_x_energy(tab.T_max)
    if f_lo > 0.0 or f_hi < 0.0:
        # no root in the table: estimate where it would be from the last grid step, so the log says how far out the state was, then hold it at the edge
        T_edge, f_edge, T_in = (tab.T_min, f_lo, tab.T_min + tab.T_step) if f_lo > 0.0 else (tab.T_max, f_hi, tab.T_max - tab.T_step)
        slope = (x_volume_minus_x_energy(T_in) - f_edge) / (T_in - T_edge)
        T = _clamp_temperature(T_edge - f_edge / slope)
    else:
        T = brentq(x_volume_minus_x_energy, tab.T_min, tab.T_max, xtol=1e-10)
    i, t = tab.locate(T)
    v_l, v_v = tab.value("v_l", i, t), tab.value("v_v", i, t)
    return T, (v - v_l) / (v_v - v_l)


def saturation_temperature(p: float) -> float:
    """
    temp at which the saturation pressure is p for the two-phase injector models
    p_sat rises monotonically with T, the root is unique; pressures outside the table are held at its edge
    """
    tab = _active
    p_lo, p_hi = tab.values["p"][0], tab.values["p"][-1]
    if p <= p_lo:
        return tab.T_min
    if p >= p_hi:
        return tab.T_max

    def p_minus_target(T):
        i, t = tab.locate(T)
        return tab.value("p", i, t) - p

    return brentq(p_minus_target, tab.T_min, tab.T_max, xtol=1e-10)


#####################
# table excursions: temperatures the run asked for outside the table, reported as warnings at the end of the run
####################
_EXCURSIONS: dict[str, dict] = {}

# clear the log between simulations run back to back
def reset_N2O_excursion_log() -> None:
    _EXCURSIONS.clear()

# what the current run asked for outside the table, ordered by overshoot magnitude
def N2O_excursions() -> dict:
    return {k: dict(v) for k, v in sorted(_EXCURSIONS.items(), key=lambda kv: -kv[1]["overshoot"])}

def _clamp_temperature(T: float) -> float:
    if T < _active.T_min:
        _record(T, _active.T_min, "below table minimum")
        return _active.T_min
    if T > _active.T_max:
        _record(T, _active.T_max, "above table maximum")
        return _active.T_max
    return T

def _record(requested: float, clamped: float, limit: str) -> None:
    entry = _EXCURSIONS.get(limit)
    overshoot = abs(requested - clamped)
    if entry is None:
        _EXCURSIONS[limit] = {"limit": limit, "table_edge": clamped, "worst_requested": requested, "overshoot": overshoot, "count": 1}
        return
    entry["count"] += 1
    if overshoot > entry["overshoot"]:
        entry["worst_requested"] = requested
        entry["overshoot"] = overshoot


# the default table is ready as soon as the module is imported
select_N2O_table(DEFAULT_TABLE)
