"""
Handles rocket kinematics, partitioned by phase
- the rocket starts on a launch rail and, once off it, flies a gravity turn with the thrust along the velocity
- the drag coefficient input is the low-speed value, and a generic Mach shape (Lee & Aldredge 2015) scales it.
- Joel's flight model (joel_1dof; Jean-Philyppe 2023 Sections 2.1.4 and 3.1.5) runs on the same equations: a straight line at the launch angle until apogee, then a vertical descent, with the dry mass from burnout on.
"""

import math
import re
from pathlib import Path

import numpy as np

####################### drag curves
# the drag curve appears inside the config as {"name": ..., "points": [[Mach, C_d motor off, C_d motor on], ...]}

def drag_curve_arrays(curve) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    returns drag curve (Mach, C_d motor off, C_d motor on), or a ValueError
    """
    if isinstance(curve, str):
        raise ValueError(f"Drag curve should be part of the config, not the name of a file ('{curve}'). Import as a CSV with 'Import new curve' i nthe UI")
    name = curve.get("name") if isinstance(curve, dict) else None
    points = curve.get("points") if isinstance(curve, dict) else None
    if not isinstance(name, str) or not isinstance(points, list):
        raise ValueError(f"Drag curve must be {{\"name\": ..., \"points\": [[Mach, C_d], ...]}}, got {str(curve)[:80]}.")
    try:
        rows = [[float(cell) for cell in row] + ([float(row[1])] if len(row) == 2 else []) for row in points]
        table = np.array(rows, dtype=float)
    except (TypeError, ValueError, IndexError):
        raise ValueError(f"Drag curve '{name}' needs rows of numbers.") from None
    if table.ndim != 2 or table.shape[0] < 2 or table.shape[1] != 3 or not np.all(np.isfinite(table)):
        raise ValueError(f"Drag curve '{name}' needs at least two rows of Mach, C_d (and optionally a motor-on C_d).")
    if np.any(np.diff(table[:, 0]) <= 0) or table[0, 0] < 0 or np.any(table[:, 1:] <= 0):
        raise ValueError(f"Drag curve '{name}' needs Mach numbers that start at 0 or above and increase, and positive drag coefficients.")
    return table[:, 0], table[:, 1], table[:, 2]

_CURVE_CACHE = [None, None] # the last curve and its arrays, so the RHS doesn't rebuild them at every call

def _curve(curve) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if _CURVE_CACHE[0] is not curve:
        _CURVE_CACHE[:] = [curve, drag_curve_arrays(curve)]
    return _CURVE_CACHE[1]

_COMPONENT_DRAG = ("axial", "friction", "pressure", "base") # OpenRocket's partial drag coefficients
DRAG_BIN = 0.02 # Mach

def read_drag_curve_file(path) -> dict:
    """
    a drag curve from a CSV, as {"name": file name, "points": ...}. Reads two kinds of file:
    - a table: Mach, then one or two drag columns (used motor on and off) or (off, then on)
    - an OpenRocket simulation export (Plot / export, Export data)
    """
    path = Path(path)
    name = path.stem
    lines = [line.strip().replace("\u200b", "") for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines()]
    body = [line for line in lines if line and not line.startswith("#")]
    sep = next((s for s in (";", "\t", ",") if body and all(s in line for line in body[:5])), None)
    split = (lambda line: [cell.strip() for cell in line.split(sep)]) if sep else (lambda line: line.split())
    number = (lambda cell: float(cell.replace(",", "."))) if sep == ";" else float

    header, comment_header, apogee_time, rows = None, None, None, []
    for line in lines:
        if not line:
            continue
        if line.startswith("#"):
            text = line.lstrip("#").strip()
            event = re.match(r"Event\s+APOGEE\s+occurred at t\s*=\s*([-+0-9.eE]+)", text)
            if event:
                apogee_time = float(event.group(1))
            elif not rows and "mach" in text.lower() and len(split(text)) >= 2:
                comment_header = split(text) # OpenRocket's column names; the last such line before the data
            continue
        cells = split(line)
        try:
            rows.append([number(cell) if cell not in ("", "NaN", "nan") else math.nan for cell in cells])
        except ValueError:
            if header is None and not rows:
                header = cells
                continue
            raise ValueError(f"'{path.name}' has a row that isn't numbers: {line[:60]}") from None
    header = header or comment_header
    if len(rows) < 2:
        raise ValueError(f"'{path.name}' has fewer than two rows of numbers.")
    width = min(len(row) for row in rows)
    table = np.array([row[:width] for row in rows], dtype=float)

    def column(*words, exclude=()):
        if header is None:
            return None
        for i, cell in enumerate(header[:width]):
            label = re.sub(r"\(.*?\)", "", cell).strip().lower()
            if any(word in label for word in words) and not any(word in label for word in exclude):
                return i
        return None

    if header is None:
        if width > 3:
            raise ValueError(f"'{path.name}' has {width} columns and no header row naming them: give it Mach, C_d and optionally a motor-on C_d, or a header.")
        mach_col, off_col, on_col = 0, 1, (2 if width == 3 else None)
    else:
        mach_col = column("mach")
        drag_cols = [i for i, cell in enumerate(header[:width])
                            if (cell.strip().lower().startswith("cd") or "drag coefficient" in cell.lower())
                            and not any(word in cell.lower() for word in _COMPONENT_DRAG)]
        on_cols = [i for i in drag_cols if re.search(r"(^|[^a-z])on([^a-z]|$)", header[i].lower()) and "off" not in header[i].lower()]
        off_cols = [i for i in drag_cols if i not in on_cols]
        if mach_col is None or not drag_cols:
            raise ValueError(f"'{path.name}' needs a Mach column and a drag coefficient column; its columns are {', '.join(header[:width])}. From OpenRocket, tick Mach number and Drag coefficient in Export data.")
        off_col = (off_cols or on_cols)[0]
        on_col = on_cols[0] if on_cols and off_cols else None

    keep = np.isfinite(table[:, mach_col]) & np.isfinite(table[:, off_col])
    aoa_col = column("aoa", "angle of attack")
    if aoa_col is not None:
        keep &= np.abs(table[:, aoa_col]) == np.nanmin(np.abs(table[:, aoa_col]))
    time_col = column("time")
    if time_col is None: # a table
        table = table[keep]
        mach, order = np.unique(table[:, mach_col], return_inverse=True) # duplicate Mach numbers are averaged
        off = np.bincount(order, table[:, off_col]) / np.bincount(order)
        on = np.bincount(order, table[:, on_col]) / np.bincount(order) if on_col is not None else off
    else: # a flight: the climb to apogee, at the points with a drag coefficient (none on the pad)
        keep &= (table[:, off_col] > 0) & (table[:, mach_col] >= 0)
        altitude, climb = column("altitude"), column("vertical velocity")
        if altitude is None and climb is None and apogee_time is None:
            raise ValueError(f"'{path.name}' is a flight export without an Altitude or Vertical velocity column or an APOGEE event. In OpenRocket's Export data, tick Altitude too.")
        if altitude is not None:
            keep &= np.arange(len(table)) <= np.nanargmax(table[:, altitude])
        elif climb is not None:
            falling = np.flatnonzero((table[:, climb] < 0) & (np.maximum.accumulate(np.nan_to_num(table[:, climb])) > 0))
            if falling.size:
                keep &= np.arange(len(table)) < falling[0]
        else:
            keep &= table[:, time_col] <= apogee_time
        table = table[keep]
        thrust = column("thrust")
        groups = [table[table[:, thrust] > 0], table[table[:, thrust] <= 0]] if thrust is not None else [table, table]
        bins = np.unique(np.round(table[:, mach_col] / DRAG_BIN))
        mach = np.array([table[np.round(table[:, mach_col] / DRAG_BIN) == b, mach_col].mean() for b in bins])
        curves = []
        for group in (groups[1], groups[0]) if thrust is not None else groups: # motor off, then on
            if len(group) == 0:
                curves.append(None)
                continue
            group_bins = np.round(group[:, mach_col] / DRAG_BIN)
            centres = np.unique(group_bins)
            means = np.array([group[group_bins == b, off_col].mean() for b in centres])
            curves.append(np.interp(mach, np.array([group[group_bins == b, mach_col].mean() for b in centres]), means))
        off, on = (curves[0] if curves[0] is not None else curves[1]), (curves[1] if curves[1] is not None else curves[0])
    points = [[float(m), float(a), float(b)] for m, a, b in zip(mach, off, on)]
    if time_col is not None: # averages: no more digits than the data has
        points = [[round(m, 4), round(a, 5), round(b, 5)] for m, a, b in points]
    if len(points) < 2:
        raise ValueError(f"'{path.name}' gives fewer than two usable Mach numbers.")
    curve = {"name": name, "points": points}
    drag_curve_arrays(curve)
    return curve

# Lee & Aldredge's C_d = C_d0 [1 + R_d f_d(M)] (Aerosp. Sci. Technol. 46 (2015), Section 5.2), f_d = A0 M^6 to Mach 1, 1 - A1 (M - M1)^4 to M2, then A2 / (M + 1 - M2). Coefficients chosen from power-off curves of 12 university rockets, normalized at Mach 0.3. 
DRAG_RISE, DRAG_M1, DRAG_M2, DRAG_A0 = 0.40, 1.2, 1.325, 0.75
DRAG_A1 = (1.0 - DRAG_A0) / (DRAG_M1 - 1.0) ** 4
DRAG_A2 = 1.0 - DRAG_A1 * (DRAG_M2 - DRAG_M1) ** 4

def drag_mach_shape(mach: float) -> float:
    """
    C_d / C_d0 at given Mach number (1 at rest, 1.4 at the transonic peak (Mach 1.2), 1.23 at Mach 2)
    """
    if mach <= 1.0:
        f_d = DRAG_A0 * mach ** 6
    elif mach <= DRAG_M2:
        f_d = 1.0 - DRAG_A1 * (mach - DRAG_M1) ** 4
    else:
        f_d = DRAG_A2 / (mach + 1.0 - DRAG_M2)
    return 1.0 + DRAG_RISE * f_d

def drag_coefficient(mach: float, rocket_inputs: dict, motor_on: bool, mach_shape: bool = True) -> float:
    """
    Returns the rocket's drag coefficient (the low-speed input times the generic Mach shape) 
    mach_shape=False for Joel's model, whose drag coefficient is constant)
    """
    if "rocket_drag_curve" not in rocket_inputs:
        C_d0 = rocket_inputs["rocket_drag_coefficient"]
        return C_d0 * drag_mach_shape(mach) if mach_shape else C_d0
    curve_mach, C_d_off, C_d_on = _curve(rocket_inputs["rocket_drag_curve"])
    return float(np.interp(mach, curve_mach, C_d_on if motor_on else C_d_off))


####################### helpers
def rocket_mass(state_vector: dict, rocket_inputs: dict, constants: dict) -> float:
    """dry mass plus the oxidizer in the tank, the gas in the chamber and the unburnt grain"""
    R_f = rocket_inputs["chamber_fuel_external_radius"]
    m_grain = max(math.pi * rocket_inputs["chamber_fuel_density"] * rocket_inputs["chamber_fuel_length"] * (R_f**2 - state_vector["r_f"]**2), 0.0)
    return (rocket_inputs.get("rocket_dry_mass", 0.0) + state_vector["n_T"] * constants["nitrous_oxide_molar_mass"] + state_vector["m_o"] + state_vector["m_f"] + m_grain)

def rail_travel(state_vector: dict, rocket_inputs: dict) -> float:
    """distance traveled along the launch rail"""
    theta = rocket_inputs["rocket_launch_angle"]
    return state_vector["sx_R"] * math.sin(theta) + (state_vector["sy_R"] - rocket_inputs["launch_site_altitude_asl"]) * math.cos(theta)

def gravity(altitude_asl: float, constants: dict) -> float:
    """
    calculates gravity as a function of height
    g = g_SL [r_E / (r_E + z)]^2
    """
    r_E = constants["earth_radius"]
    return constants["sea_level_gravity"] * (r_E / (r_E + altitude_asl)) ** 2


####################### 2-DOF model
PAD_TOLERANCE = 1e-3 # [m] and [m/s]

def _trajectory(state_vector, rocket_inputs, live, constants, F_thrust, parachute=None, on_line=False, m_R=None, mach_shape=True):
    """
    on_line: the rocket moves along the launch line (e.g., the rail, or Joel's whole ascent)
    m_R: rocket mass; None for the rocket as it is
    mach_shape: the drag coefficient follows the generic Mach shape; False for Joel's constant drag coefficient
    """
    if m_R is None:
        m_R = rocket_mass(state_vector, rocket_inputs, constants)
    g = gravity(state_vector["sy_R"], constants)
    vx_R, vy_R = state_vector["vx_R"], state_vector["vy_R"]
    v = math.hypot(vx_R, vy_R)

    # drag, the rocket's own plus a parachute's from apogee on
    mach = v / live["c_amb"]
    C_d = drag_coefficient(mach, rocket_inputs, F_thrust > 0.0, mach_shape)
    drag_area = C_d * rocket_inputs["rocket_frontal_area"]
    if parachute:
        drag_area += rocket_inputs[f"{parachute}_parachute_drag_coefficient"] * rocket_inputs[f"{parachute}_parachute_frontal_area"]
    half_rho = 0.5 * live["rho_amb"]

    if on_line:
        # on the line: thrust, drag and velocity lie along it, and the rail cancels every force normal to it (Eq. rail)
        theta = rocket_inputs["rocket_launch_angle"]
        e_x, e_y = math.sin(theta), math.cos(theta)
        v_along = vx_R * e_x + vy_R * e_y
        D = half_rho * v_along * abs(v_along) * drag_area
        a_rail = (F_thrust - D) / m_R - g * e_y
        # the pad holds the rocket up until the thrust can lift it
        if rail_travel(state_vector, rocket_inputs) <= PAD_TOLERANCE and v_along <= PAD_TOLERANCE:
            a_rail = max(a_rail, 0.0)
        ax_R, ay_R = a_rail * e_x, a_rail * e_y
    else:
        # off the rail: thrust follows the velocity
        D = half_rho * v * v * drag_area
        u_x, u_y = (vx_R / v, vy_R / v) if v > 0.0 else (0.0, 0.0)
        ax_R = (F_thrust - D) * u_x / m_R
        ay_R = (F_thrust - D) * u_y / m_R - g

    return {
        "vx_R": vx_R, # horizontal velocity (derivative of sx_R)
        "vy_R": vy_R, # vertical velocity
        "ax_R": ax_R, # horizontal acceleration
        "ay_R": ay_R, # vertical acceleration
        "m_R": m_R, # rocket mass [kg]
        "mach_number": mach,
        "C_d_rocket": C_d, # the rocket's drag coefficient at this Mach number
        "drag_force": D, # rocket and parachute drag [N]
        "g_local": g, # gravity at this altitude [m/s^2]
    }

def _on_rail(state_vector, rocket_inputs) -> bool:
    return rail_travel(state_vector, rocket_inputs) < rocket_inputs["rail_guided_length"]

# phases 1-5 (engine running)
def trajectory_powered_ascent(t, state_vector, rocket_inputs, live, constants):
    return _trajectory(state_vector, rocket_inputs, live, constants, live["F_thrust"], on_line=_on_rail(state_vector, rocket_inputs))

# phase 6; on the rail still if the engine stopped before the rocket left it
def trajectory_coasting(t, state_vector, rocket_inputs, live, constants):
    return _trajectory(state_vector, rocket_inputs, live, constants, 0.0, on_line=_on_rail(state_vector, rocket_inputs))

# phase 7
def trajectory_drogue_descent(t, state_vector, rocket_inputs, live, constants):
    return _trajectory(state_vector, rocket_inputs, live, constants, 0.0, parachute="drogue")

# phase 8
def trajectory_main_descent(t, state_vector, rocket_inputs, live, constants):
    return _trajectory(state_vector, rocket_inputs, live, constants, 0.0, parachute="main")


####################### Joel's 1-D flight

# phases 1-5
def trajectory_joel_powered_ascent(t, state_vector, rocket_inputs, live, constants):
    return _trajectory(state_vector, rocket_inputs, live, constants, live["F_thrust"], on_line=True, mach_shape=False)

# phase 6
def trajectory_joel_coasting(t, state_vector, rocket_inputs, live, constants):
    return _trajectory(state_vector, rocket_inputs, live, constants, 0.0, on_line=True, m_R=rocket_inputs["rocket_dry_mass"], mach_shape=False)

# phase 7
def trajectory_joel_drogue_descent(t, state_vector, rocket_inputs, live, constants):
    return _trajectory(state_vector, rocket_inputs, live, constants, 0.0, parachute="drogue", m_R=rocket_inputs["rocket_dry_mass"], mach_shape=False)

# phase 8
def trajectory_joel_main_descent(t, state_vector, rocket_inputs, live, constants):
    return _trajectory(state_vector, rocket_inputs, live, constants, 0.0, parachute="main", m_R=rocket_inputs["rocket_dry_mass"], mach_shape=False)


####################### static fire
# phases 1-5: rocket held at the site, run ends when the engine stops
def trajectory_static_fire(t, state_vector, rocket_inputs, live, constants):
    return {"vx_R": 0.0, "vy_R": 0.0, "ax_R": 0.0, "ay_R": 0.0, "m_R": rocket_mass(state_vector, rocket_inputs, constants)}
