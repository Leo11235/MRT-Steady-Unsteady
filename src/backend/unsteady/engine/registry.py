"""
This file maps string model names form the JSON inputs config to the actual physics code inside src/backend/unsteady/physics/CVs


PHASE DEFINITIONS (v1.6.3 numbering):
phase_1: Ignition and startup ramp
phase_2: Liquid blowdown (the outlet draws liquid)
phase_3: Liquid-vapor blend (the outlet goes from liquid to two-phase mixture as the level reaches it)
phase_4: Vapor blowdown (only mixture leaves the tank; the contents stay saturated until it is empty)
phase_5: Vapor purge (fuel burned through while the tank still feeds the chamber)
phase_6: Coasting (ballistic flight)
phase_7: Drogue descent (drogue parachute)
phase_8: Main descent (main parachute)
A fuel burnout while the outlet still draws mostly liquid (a liquid quench) ends the run instead; it has no phase.
"""

import src.backend.unsteady.physics.CVs.CV1_tank as CV1
import src.backend.unsteady.physics.CVs.CV2_valve as CV2
import src.backend.unsteady.physics.CVs.CV3_injector as CV3
import src.backend.unsteady.physics.CVs.CV4_chamber as CV4
import src.backend.unsteady.physics.CVs.CV5_nozzle as CV5
import src.backend.unsteady.physics.CVs.CV6_trajectory as CV6

# list out every function for each CV/model & which phase(s) each function belongs to
ENGINE_PHASES = ("phase_1", "phase_2", "phase_3", "phase_4", "phase_5")

CV_REGISTRY = {
    "CV1_tank": {
        "saturated_equilibrium": {
            ("phase_1", "phase_2", "phase_3"): CV1.tank_draining_liquid,
            ("phase_4", "phase_5"): CV1.tank_draining_mixture
        },
        "joel_polytropic": {
            ("phase_1", "phase_2", "phase_3"): CV1.tank_joel_liquid,
            ("phase_4", "phase_5"): CV1.tank_joel_polytropic_vapor
        }
    },
    "CV2_valve": {
        "smoothstep": {ENGINE_PHASES: CV2.valve_smoothstep},
        "linear": {ENGINE_PHASES: CV2.valve_linear_ramp},
        "sigmoid": {ENGINE_PHASES: CV2.valve_sigmoid_ramp},
        "instant": {ENGINE_PHASES: CV2.valve_instant}
    },
    "CV3_injector": {
        "SPI": {ENGINE_PHASES: CV3.injector_spi},
        "NHNE": {ENGINE_PHASES: CV3.injector_nhne},
    },
    "CV4_chamber": {
        "0D_quasi_steady": {
            ("phase_1", "phase_2", "phase_3", "phase_4"): CV4.chamber_joel_unsteady,
            ("phase_5",): CV4.chamber_residual_blowdown
        }
    },
    "CV5_nozzle": {
        "1D_frozen": {
            ("phase_1", "phase_2", "phase_3", "phase_4"): CV5.nozzle_joel_unsteady,
            ("phase_5",): CV5.nozzle_residual_blowdown
        }
    },
    "CV6_trajectory": {
        "2dof": {
            ENGINE_PHASES: CV6.trajectory_powered_ascent,
            ("phase_6",): CV6.trajectory_coasting,
            ("phase_7",): CV6.trajectory_drogue_descent,
            ("phase_8",): CV6.trajectory_main_descent
        },
        "joel_1dof": {
            ENGINE_PHASES: CV6.trajectory_joel_powered_ascent,
            ("phase_6",): CV6.trajectory_joel_coasting,
            ("phase_7",): CV6.trajectory_joel_drogue_descent,
            ("phase_8",): CV6.trajectory_joel_main_descent
        },
        "static_fire": {ENGINE_PHASES: CV6.trajectory_static_fire}
    }
}


def get_active_functions(cv_models_dict: dict, current_phase: str) -> dict:
    """
    takes CV_models dict (contains which models to use for which CVs), 
    returns a dict of the corresponding functions to run in solve_ivp
    
    a CV with nothing to do in this phase maps to None
    """
    active_funcs = {}
    for cv_name, model_string in cv_models_dict.items():
        try:
            available_phases = CV_REGISTRY[cv_name][model_string]
        except KeyError:
            raise KeyError(f"Model '{model_string}' for {cv_name} is not registered in registry.py")
        active_funcs[cv_name] = next((func for phases, func in available_phases.items() if current_phase in phases), None)
    return active_funcs
