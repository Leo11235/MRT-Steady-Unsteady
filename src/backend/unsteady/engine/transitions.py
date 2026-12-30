"""
Contains all event triggers and their corresponding transition handlers for the unsteady simulation, organized by phase.

Each event is a function of (t, y, ...) that solve_ivp watches for a zero crossing. A terminal event's handler gets the state at the crossing and returns (state, next phase, metadata to carry into the next phase). 

Leaving the launch rail (the only non-terminal event) has a handler that returns what to record; the integrator carries on.
"""

from src.backend.unsteady.engine.objects import StateVector
from src.backend.unsteady.engine.rhs import evaluate
from src.backend.unsteady.physics.CVs.CV1_tank import BLEND_START, liquid_share_of_load
from src.backend.unsteady.physics.atmosphere.atmosphere import ambient
from src.backend.unsteady.physics.CVs.CV6_trajectory import rail_travel

QUENCH_LIMIT = 0.5 # a fuel burnout while the blend weight is at or below this floods the chamber with liquid


# HELPERS
def _live(t, y, rocket_inputs, cv_funcs, constants, phase_metadata) -> dict:
    """every derived value at (t, y), exactly as the integrator sees it"""
    return evaluate(t, StateVector.unpack(y), rocket_inputs, cv_funcs, constants, phase_metadata)[1]

def _capture_burnout_metadata(current_time, live):
    """freeze the chamber gas and the feed temperature at the moment the engine stops burning"""
    return {
        "t_burnout": current_time,
        "T_c_burnout": live.get("T_c", 3000.0),
        "W_c_burnout": live.get("W_c", 0.025),
        "gamma_f_burnout": live.get("gamma_f", 1.2),
        "T_feed_burnout": live.get("T_T", 290.0),
    }

def _launched(state, rocket_inputs) -> bool:
    return state["sy_R"] >= rocket_inputs.get("launch_site_altitude_asl", 0.0) + 1.0


# ========================================================
# =================== ENGINE PHASES ======================
# ========================================================

# the grain's whole web is gone
def event_fuel_burnout(t, y, rocket_inputs, cv_funcs, constants, phase_metadata):
    return rocket_inputs["chamber_fuel_external_radius"] - StateVector.unpack(y)["r_f"]
event_fuel_burnout.terminal = True
event_fuel_burnout.direction = -1
def transition_fuel_burnout(state, rocket_inputs, current_time, live):
    state["r_f"] = rocket_inputs["chamber_fuel_external_radius"]
    # the outlet still draws mostly liquid: raw liquid oxidizer floods a chamber with no fuel, which the model doesn't cover.
    if live.get("chi", 1.0) <= QUENCH_LIMIT:
        return state, "terminal_liquid_quench", _capture_burnout_metadata(current_time, live)
    return state, "phase_5", _capture_burnout_metadata(current_time, live)

# the liquid level reaches the outlet: the blend weight leaves 0
def event_blend_start(t, y, rocket_inputs, cv_funcs, constants, phase_metadata):
    n_l = _live(t, y, rocket_inputs, cv_funcs, constants, phase_metadata)["n_l"]
    return liquid_share_of_load(n_l, rocket_inputs, constants) - BLEND_START
event_blend_start.terminal = True
event_blend_start.direction = -1
def transition_blend_start(state, rocket_inputs, current_time, live):
    return state, "phase_3", {}

# the outflow is essentially all mixture; each tank model says when through its "vapor_switch" (v1.6.4)
def event_blend_complete(t, y, rocket_inputs, cv_funcs, constants, phase_metadata):
    return _live(t, y, rocket_inputs, cv_funcs, constants, phase_metadata)["vapor_switch"]
event_blend_complete.terminal = True
event_blend_complete.direction = 1
def transition_blend_complete(state, rocket_inputs, current_time, live):
    vapor_start = {"vapor_start_T": live["T_T"], "vapor_start_n": state["n_T"], "vapor_start_p": live["p_T"]}
    return state, "phase_4", {"frozen_inputs": vapor_start}

def event_ignition_pressure_reached(t, y, rocket_inputs, cv_funcs, constants, phase_metadata):
    state = StateVector.unpack(y)
    p_amb = ambient(state["sy_R"], rocket_inputs)["p_amb"]
    return (p_amb + rocket_inputs.get("ignition_delta_p", 500000.0)) - state["p_C"]
event_ignition_pressure_reached.terminal = True
event_ignition_pressure_reached.direction = -1
def transition_ignition_pressure_reached(state, rocket_inputs, current_time, live):
    return state, "phase_2", {}

# thrust too small a share of the weight to matter
# vapor blowdown decays asymptotically, so there is always some thrust left; better to cut it off than wasting half the simulation time finding 10 N*s of impulse
def event_thrust_below_floor(t, y, rocket_inputs, cv_funcs, constants, phase_metadata):
    k = rocket_inputs.get("min_thrust_to_weight", 0.02)
    if k <= 0.0:
        return 1.0
    live = _live(t, y, rocket_inputs, cv_funcs, constants, phase_metadata)
    return live["F_thrust"] - k * live["m_R"] * constants["sea_level_gravity"]
event_thrust_below_floor.terminal = True
event_thrust_below_floor.direction = -1
def transition_thrust_below_floor(state, rocket_inputs, current_time, live):
    return state, "phase_6", _capture_burnout_metadata(current_time, live) # engine is done, skip the purge

# the chamber has bled down to near ambient: the burn (or the purge) is over
def event_chamber_near_ambient(t, y, rocket_inputs, cv_funcs, constants, phase_metadata):
    state = StateVector.unpack(y)
    p_amb = ambient(state["sy_R"], rocket_inputs)["p_amb"]
    return state["p_C"] - rocket_inputs.get("k_amb", 1.05) * p_amb
event_chamber_near_ambient.terminal = True
event_chamber_near_ambient.direction = -1
def transition_chamber_near_ambient(state, rocket_inputs, current_time, live):
    return state, "phase_6", _capture_burnout_metadata(current_time, live)

# rocket fell back below the pad while the engine was firing
def event_ground_impact(t, y, rocket_inputs, cv_funcs, constants, phase_metadata):
    return StateVector.unpack(y)["sy_R"] - rocket_inputs["launch_site_altitude_asl"] + 0.01
event_ground_impact.terminal = True
event_ground_impact.direction = -1
def transition_ground_impact(state, rocket_inputs, current_time, live):
    return state, "terminal_ground_impact", {}

# the rocket leaves the launch rail
def event_rail_departure(t, y, rocket_inputs, cv_funcs, constants, phase_metadata):
    if rocket_inputs.get("rail_guided_length") is None: # static fire: no rail
        return -1.0
    return rail_travel(StateVector.unpack(y), rocket_inputs) - rocket_inputs["rail_guided_length"]
event_rail_departure.terminal = False
event_rail_departure.direction = 1
def record_rail_departure(state, rocket_inputs, current_time, live):
    return {"rail_departure_time": current_time, "rail_departure_speed": (state["vx_R"]**2 + state["vy_R"]**2) ** 0.5}


# ========================================================
# ================== FLIGHT PHASES =======================
# ========================================================

def event_apogee_reached(t, y, rocket_inputs, cv_funcs, constants, phase_metadata):
    state = StateVector.unpack(y)
    return state["vy_R"] if _launched(state, rocket_inputs) else 1.0 # ignored on the pad
event_apogee_reached.terminal = True
event_apogee_reached.direction = -1
def _main_deploy_asl(rocket_inputs) -> float:
    return rocket_inputs.get("launch_site_altitude_asl", 0.0) + rocket_inputs.get("main_parachute_deployment_altitude_agl", 450.0)

def transition_apogee_reached(state, rocket_inputs, current_time, live):
    # an apogee at or below the main's deployment altitude opens the main there
    if state["sy_R"] <= _main_deploy_asl(rocket_inputs):
        return state, "phase_8", {}
    return state, "phase_7", {}

def event_main_deployment_altitude_reached_descending(t, y, rocket_inputs, cv_funcs, constants, phase_metadata):
    state = StateVector.unpack(y)
    return state["sy_R"] - _main_deploy_asl(rocket_inputs)
event_main_deployment_altitude_reached_descending.terminal = True
event_main_deployment_altitude_reached_descending.direction = -1
def transition_main_deployment_altitude_reached_descending(state, rocket_inputs, current_time, live):
    return state, "phase_8", {}

def event_landing(t, y, rocket_inputs, cv_funcs, constants, phase_metadata):
    return StateVector.unpack(y)["sy_R"] - rocket_inputs["launch_site_altitude_asl"]
event_landing.terminal = True
event_landing.direction = -1
def transition_landing(state, rocket_inputs, current_time, live):
    state["sy_R"] = rocket_inputs["launch_site_altitude_asl"]
    return state, "terminal_success_landed", {}


# ========================================================
# ====================== REGISTRY ========================
# ========================================================
# (event, handler) pairs watched in each phase
RAIL = (event_rail_departure, record_rail_departure) # watched until the rocket can no longer be on the rail
GROUND = (event_ground_impact, transition_ground_impact) # while the engine fires
APOGEE = (event_apogee_reached, transition_apogee_reached)
TRANSITION_REGISTRY = {
    "phase_1": [(event_fuel_burnout, transition_fuel_burnout), # the outlet still draws liquid, so this is a quench
                (event_blend_start, transition_blend_start),
                (event_ignition_pressure_reached, transition_ignition_pressure_reached),
                APOGEE, RAIL, GROUND],
    "phase_2": [(event_fuel_burnout, transition_fuel_burnout), # quench
                (event_blend_start, transition_blend_start),
                APOGEE,
                (event_thrust_below_floor, transition_thrust_below_floor), RAIL, GROUND],
    "phase_3": [(event_fuel_burnout, transition_fuel_burnout), # quench or purge, depending on how far the blend has got
                (event_blend_complete, transition_blend_complete),
                (event_chamber_near_ambient, transition_chamber_near_ambient),
                APOGEE,
                (event_thrust_below_floor, transition_thrust_below_floor), RAIL, GROUND],
    "phase_4": [(event_fuel_burnout, transition_fuel_burnout), # purge
                (event_chamber_near_ambient, transition_chamber_near_ambient),
                APOGEE,
                (event_thrust_below_floor, transition_thrust_below_floor), RAIL, GROUND],
    "phase_5": [(event_chamber_near_ambient, transition_chamber_near_ambient), APOGEE, RAIL, GROUND],
    "phase_6": [(event_landing, transition_landing), APOGEE, RAIL],
    "phase_7": [(event_landing, transition_landing),
                (event_main_deployment_altitude_reached_descending, transition_main_deployment_altitude_reached_descending)],
    "phase_8": [(event_landing, transition_landing)],
}



# ========================================================
# ================== TERMINAL STATES =====================
# ========================================================
"""
Records what each way of ending a run means. Kept here with transitions so that adding a new terminal state and describing it only require changing one file. 
Each terminal state has: 
    code: unique identifier for that state
    completed_nominally: T/F whether the simulation ran normally or had to abort
    severity: the warning severity, see warnings.py
    message: a message describing the state
    console: what gets printed to the console
"""

TERMINAL_STATES = {
    "terminal_success_landed": {
        "code": "success_landed",
        "completed_nominally": True,
        "severity": "advisory",
        "message": "Rocket completed the full flight and landed.",
        "console": "[SUCCESS] Rocket landed",
    },
    "terminal_static_fire_complete": {
        "code": "static_fire_complete",
        "completed_nominally": True,
        "severity": "advisory",
        "message": "Static fire: the engine ran until it stopped, with the rocket held at the test site, so the run has no trajectory.",
        "console": "[SUCCESS] Static fire complete",
    },
    "terminal_liquid_quench": {
        "code": "liquid_quench",
        "completed_nominally": False,
        "severity": "critical",
        "message": "Fuel grain burned through while the outlet was still drawing mostly liquid oxidizer. Raw oxidizer entering a chamber with no fuel left destroys the motor, so the simulation stops rather than guessing at a trajectory afterwards. Any performance figures in this file are computed from a truncated run.",
        "console": "[ABORT] Catastrophic liquid quench detected. Execution stopped.",
    },
    "terminal_ground_impact": {
        "code": "ground_impact",
        "completed_nominally": False,
        "severity": "critical",
        "message": "The rocket came back down to the ground while the engine was still firing. It left the rail too slowly, or too far from vertical, to climb: once off the rail the thrust follows the velocity, and gravity bent the path into the ground. A steeper launch angle or more thrust at liftoff fixes it.",
        "console": "[ABORT] Rocket hit the ground during the burn. Execution stopped.",
    },
    "terminal_ignition_failed": {
        "code": "ignition_failed",
        "completed_nominally": False,
        "severity": "critical",
        "message": "The chamber never reached ignition pressure (ambient plus ignition_delta_p) within phase 1's time budget. The injector lets too little oxidizer through for this nozzle throat, or the feed loss leaves too little pressure.",
        "console": "[ABORT] Ignition pressure never reached. Execution stopped.",
    },
    "terminal_phase_timeout": {
        "code": "phase_timeout",
        "completed_nominally": False,
        "severity": "critical",
        "message": "A phase ran out its phase_max_times budget without any transition event firing, so the run stops partway through. The state at that moment is real, but nothing after it exists. If the phase is genuinely this long (a small injector burns for a long time), raise its entry in phase_max_times under simulation_settings_override.",
        "console": "[ABORT] A phase exceeded its time budget. Execution stopped.",
    },
    "terminal_failed_to_launch": {
        "code": "failed_to_launch",
        "completed_nominally": False,
        "severity": "critical",
        "message": "The rocket never cleared the pad. Thrust-to-weight was too low to lift it, so the trajectory, apogee and recovery figures describe a rocket that did not fly. Not detected by any event: never having left the ground is a property of the whole run rather than a moment in it.",
        "console": "[ABORT] Rocket failed to leave the pad. Execution stopped.",
    },
}

_UNKNOWN_TERMINAL = {
    "code": "unknown",
    "completed_nominally": False,
    "severity": "critical",
    "message": "The simulation ended in a terminal state with no entry in TERMINAL_STATES. This is a bug in the engine, not in the rocket configuration.",
    "console": "[ABORT] Unrecognised terminal state. Execution stopped.",
}

# returns info corresponding to ending state or unknown state if not fonud
def terminal_state_info(terminal_state: str) -> dict:
    return TERMINAL_STATES.get(terminal_state, _UNKNOWN_TERMINAL)