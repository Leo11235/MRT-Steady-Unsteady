"""
The right hand side derivative function for the ODE solver, and the console table it prints
"""

import math
from src.backend.unsteady.engine.objects import StateVector
from src.backend.unsteady.physics.atmosphere.atmosphere import ambient

EVAL_COUNTER = 0 # global evaluation counter
_ROWS_PRINTED = 0 # console rows emitted, so the header can repeat

# ==============================================================================
# TERMINAL PRINTER-OUTER
# ==============================================================================

PRINT_EVERY  = 100 # evaluations between rows
HEADER_EVERY = 25 # rows between header repeats

COLUMNS = (
    ("Eval", 7, 0, lambda f: f["eval"]),
    ("Time (s)", 9, 3, lambda f: f["t"]),
    ("Height (m AGL)", 14, 1, lambda f: f["h_agl"]),
    ("Velocity (m/s)", 14, 1, lambda f: f["v_y"]),
    ("Accel (m/s2)", 13, 1, lambda f: f["a_y"]),
    ("Thrust (N)", 11, 1, lambda f: f["F"]),
    ("Tank P (bar)", 12, 2, lambda f: f["p_T"]),
    ("Tank T (K)", 10, 1, lambda f: f["T_T"]),
    ("Chamber P (bar)", 15, 2, lambda f: f["p_C"]),
    ("Chamber T (K)", 13, 1, lambda f: f["T_c"]),    
    ("Phase", 9, None, lambda f: f["phase"]),
)


def _fit(value, width: int, decimals):
    """
    render 'value' input right-aligned in EXACTLY 'width' characters
    """
    if decimals is None:
        return str(value)[:width].rjust(width)

    try:
        x = float(value)
    except (TypeError, ValueError):
        return "?".rjust(width)

    if math.isnan(x):
        return "nan".rjust(width)
    if math.isinf(x):
        return ("+inf" if x > 0 else "-inf").rjust(width)

    for places in range(decimals, -1, -1):
        text = f"{x:.{places}f}"
        if len(text) <= width:
            return text.rjust(width)
    for places in range(3, -1, -1):
        text = f"{x:.{places}e}"
        if len(text) <= width:
            return text.rjust(width)
    return "#" * width # unshowable at this width, but still exactly 'width' wide

def _row(cells) -> str:
    return "|" + "|".join(f" {cell} " for cell in cells) + "|"
def _header() -> str:
    return _row([heading[:width].center(width) for heading, width, _, _ in COLUMNS])
def _rule(fill: str) -> str:
    return "|" + "|".join(fill * (width + 2) for _, width, _, _ in COLUMNS) + "|"

def reset_console_table() -> None:
    """
    clear the counters so a second run in the same session starts at eval 1
    """
    global EVAL_COUNTER, _ROWS_PRINTED
    EVAL_COUNTER = 0
    _ROWS_PRINTED = 0

# helper
# emit one table row every PRINT_EVERY evaluations
def _eval_helper(t, state_vector, live, derivs, rocket_inputs, phase_metadata):
    global _ROWS_PRINTED

    if EVAL_COUNTER % PRINT_EVERY != 0:
        return

    fields = {
        "eval": EVAL_COUNTER,
        "t": t,
        "h_agl": state_vector["sy_R"] - rocket_inputs.get("launch_site_altitude_asl", 0.0),
        "v_y": state_vector["vy_R"],
        "a_y": derivs.get("vy_R", 0.0), # d(vy)/dt is vertical acceleration
        "F": live.get("F_thrust", 0.0),
        # p_T, T_T and T_c only exist while the engine is running
        "p_T": live.get("p_T", float("nan")) / 1e5,
        "T_T": live.get("T_T", float("nan")),
        "p_C": state_vector["p_C"] / 1e5,
        "T_c": live.get("T_c", float("nan")),
        "phase": phase_metadata.get("active_phase", "?"),
    }

    if _ROWS_PRINTED == 0:
        print(_rule("=")); print(_header()); print(_rule("="))
    elif HEADER_EVERY and _ROWS_PRINTED % HEADER_EVERY == 0:
        print(_rule("-")); print(_header()); print(_rule("-"))

    print(_row([_fit(get(fields), width, decimals) for _, width, decimals, get in COLUMNS]))
    _ROWS_PRINTED += 1


# ==============================================================================
# ONE EVALUATION OF EVERY ACTIVE CV
# ==============================================================================
PURGE_PHASE = "phase_5" # the only phase in which the chamber gas comes from shutdown_chamber_gas rather than CEA

def evaluate(t: float, state_vector: dict, rocket_inputs: dict, cv_funcs: dict, constants: dict, phase_metadata: dict) -> tuple[dict, dict]:
    """
    Derivatives of every state variable and every derived ('live') value at one instant.
    v1.6.3: the integrator (rhs below), the logger and the transition events all call this, so what gets logged is
    exactly what was integrated. It replaces seven near-identical per-phase RHS functions and phase_runner's
    _reconstruct_live. Which CVs run is decided by the registry: the engine CVs are None once the engine is done.
    """
    derivs = {var: 0.0 for var in StateVector.VARIABLES}
    live = ambient(state_vector["sy_R"], rocket_inputs) # v1.6.6: with the launch-day temperature
    # values a transition froze for the rest of the run (the tank at the switch to vapor blowdown) reach the CVs as inputs
    if "frozen_inputs" in phase_metadata:
        rocket_inputs = {**rocket_inputs, **phase_metadata["frozen_inputs"]}

    if cv_funcs.get("CV1_tank"):
        # tank contents first: the valve and injector need its pressure, volumes and enthalpies
        live.update(cv_funcs["CV1_tank"](t, state_vector, rocket_inputs, live, constants))
        live.update(cv_funcs["CV2_valve"](t, state_vector, rocket_inputs, live, constants))
        live.update(cv_funcs["CV3_injector"](t, state_vector, rocket_inputs, live, constants))
        # CV1 mass and energy balance, adiabatic walls: only the outflow changes the contents
        derivs["n_T"] = -live["n_dot_ox"]
        derivs["U_T"] = -live["H_dot_ox"]

        if phase_metadata.get("active_phase") == PURGE_PHASE:
            live.update(shutdown_chamber_gas(t, state_vector, rocket_inputs, constants, phase_metadata))
        # nozzle before chamber: the chamber's mass balance needs the nozzle flow
        live.update(cv_funcs["CV5_nozzle"](t, state_vector, rocket_inputs, live, constants))
        chamber_out = cv_funcs["CV4_chamber"](t, state_vector, rocket_inputs, live, constants)
        live.update(chamber_out)
        derivs["r_f"], derivs["m_o"], derivs["m_f"], derivs["p_C"] = chamber_out["dr_f_dt"], chamber_out["dm_o_dt"], chamber_out["dm_f_dt"], chamber_out["dp_C_dt"]
    else:
        live["F_thrust"] = 0.0 # tank, valve, injector, chamber and nozzle are frozen

    traj_out = cv_funcs["CV6_trajectory"](t, state_vector, rocket_inputs, live, constants)
    live.update(traj_out)
    derivs["sx_R"], derivs["sy_R"], derivs["vx_R"], derivs["vy_R"] = traj_out["vx_R"], traj_out["vy_R"], traj_out["ax_R"], traj_out["ay_R"]
    return derivs, live


def rhs(t: float, y: list, rocket_inputs: dict, cv_funcs: dict, constants: dict, phase_metadata: dict) -> list:
    """the derivative function solve_ivp integrates, in every phase"""
    global EVAL_COUNTER
    EVAL_COUNTER += 1
    state_vector = StateVector.unpack(y)
    derivs, live = evaluate(t, state_vector, rocket_inputs, cv_funcs, constants, phase_metadata)
    _eval_helper(t, state_vector, live, derivs, rocket_inputs, phase_metadata)
    return StateVector.to_array(derivs)


# ==============================================================================
# PHASE 5: CHAMBER GAS DURING THE PURGE
# ==============================================================================
def shutdown_chamber_gas(t, state_vector, rocket_inputs, constants, phase_metadata):
    """
    Chamber gas properties after fuel burnout (the purge, phase 5): W_c and gamma_f frozen at burnout, T_c relaxing from its burnout value toward the feed temperature with the chamber's residence time.
    """
    t_burnout = phase_metadata.get("t_burnout", 0.0)
    T_C_burnout = phase_metadata.get("T_c_burnout", 3000.0)
    T_feed = phase_metadata.get("T_feed_burnout", 290.0)
    W_c = phase_metadata.get("W_c_burnout", 0.025)
    gamma = phase_metadata.get("gamma_f_burnout", 1.2)

    # residence time: stored gas over the choked nozzle flow at burnout
    A_t = rocket_inputs["nozzle_throat_area"]
    R_spec = constants.get("universal_gas_constant", 8.31446) / W_c
    Gamma = math.sqrt(gamma * (2.0 / (gamma + 1)) ** ((gamma + 1) / (gamma - 1)))
    # the gas fills the pre- and post-combustion chambers too, not just the port
    V_C = (rocket_inputs["pre_chamber_volume"] + rocket_inputs["post_chamber_volume"]
           + math.pi * (state_vector["r_f"]**2) * rocket_inputs["chamber_fuel_length"])
    tau = max(V_C / (A_t * Gamma * math.sqrt(R_spec * max(T_C_burnout, 1.0))), 0.001)

    # the exponential flush
    decay = math.exp(-max(t - t_burnout, 0.0) / tau)
    T_C_current = T_feed + (T_C_burnout - T_feed) * decay
    dT_C_dt = -(T_C_burnout - T_feed) * decay / tau

    return {"T_c": T_C_current, "dT_c_dt": dT_C_dt, "W_c": W_c, "gamma_f": gamma}
