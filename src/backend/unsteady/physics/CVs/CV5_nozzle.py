"""
Handles nozzle flow regimes and mass flow calculations.
Returns the nozzle mass flow rate, exit velocity, and total thrust produced.
"""

import numpy as np
import math
from src.backend.unsteady.physics.CEA.CEA_interpolator import CEA_interpolation_lookup

################################# JOEL'S MODEL
def nozzle_joel_unsteady(t: float, state_vector: dict, rocket_inputs: dict, live: dict, constants: dict):
    
    # unpack values
    p_C = state_vector["p_C"]
    p_amb = live["p_amb"]
    r_t = rocket_inputs["nozzle_throat_radius"]
    r_e = rocket_inputs["nozzle_exit_radius"]
    R_u = constants["universal_gas_constant"]
    
    A_t = np.pi * r_t**2
    A_e = np.pi * r_e**2
    
    m_o = state_vector["m_o"]
    m_f = state_vector["m_f"]

    # the chamber now starts with a hot charge (variable_initialization.py)
    OF = max(m_o, 0.0) / m_f if m_f > 1e-12 else rocket_inputs.get("initial_chamber_OF", 7.0)
    cea = CEA_interpolation_lookup(OF, p_C)
    T_c, W_c, cstar = cea.T_c, cea.W_c, cea.cstar
    dT_dOF, dT_dp, dW_dOF, dW_dp = cea.dT_dOF, cea.dT_dp, cea.dW_dOF, cea.dW_dp
    
    # cstar (c*) is theoretical, in m/s. CEA returns this theoretical value, while only a fraction eta of it is really achieved in the chamber
    eta_cstar = rocket_inputs["chamber_cstar_efficiency"] # only unpack eta if we really need it
    # c* scales with sqrt(T_c)
    T_c *= eta_cstar**2
    # the CEA derivatives arrive as separate numbers and do not follow T_c on their own; scaling them keeps dT/T, which CV4's pressure ODE uses, unchanged
    dT_dOF *= eta_cstar**2
    dT_dp *= eta_cstar**2
    # scale cstar to the real value
    # kept as cstar even though it's a new variable as of v1.7 to make return statements simpler
    cstar *= eta_cstar

    # the flow through the nozzle is frozen (assumption 2), so it expands with the frozen gamma_f; the equilibrium gamma is kept in the outputs for comparison
    flow = _nozzle_flow(p_C, p_amb, T_c, W_c, cea.gamma_f, A_t, A_e, R_u, rocket_inputs)

    return {**flow,
            "OF": OF, "T_c": T_c, "W_c": W_c, "gamma": cea.gamma, "gamma_f": cea.gamma_f, "cstar": cstar,
            "dT_dOF": dT_dOF, "dW_dOF": dW_dOF, "dT_dp": dT_dp, "dW_dp": dW_dp}


def _nozzle_flow(p_C, p_amb, T_c, W_c, gamma, A_t, A_e, R_u, rocket_inputs):
    """
    as of v1.7:
        Joel's quasi-1D nozzle (all regimes) for given stagnation properties. Shared by the burning phases and the residual blowdown, which in v1.6 used a separate, simpler model (nozzle_residual_blowdown) whose thrust jumped at the switch.
        thrust F = eta_F (lambda m_dot v_e + (p_e - p_amb) A_e), with the conical divergence factor lambda and the nozzle efficiency eta_F from compute_rocket_variables (both 1 reproduces Joel's ideal nozzle).
    """
    A_ratio = A_e / A_t
    # nothing leaves the nozzle unless the chamber is above ambient 
    if p_C <= p_amb:
        return {"m_dot_n": 0.0, "F_thrust": 0.0, "p_e": p_amb, "M_e": 0.0, "v_e": 0.0, "flow_regime": "sub_ambient"}

    # critical Mach and Pressure Calculations (ANALYTICAL BYPASS)
    G = (gamma + 1.0) / (2.0 * (gamma - 1.0))
    
    # subsonic M1 (Newton-Raphson)
    M_1 = 0.1 # robust initial guess
    for _ in range(10):
        term_inner = (2.0 / (gamma + 1.0)) * (1.0 + (gamma - 1.0) / 2.0 * M_1**2)
        F = (1.0 / M_1) * term_inner**G
        f = F - A_ratio
        dF_dM = -(1.0 / M_1**2) * term_inner**G + (1.0 / M_1) * G * term_inner**(G-1.0) * (2.0 / (gamma + 1.0)) * (gamma - 1.0) * M_1
        # clip to prevent the solver from wandering into negative or supersonic territory
        M_1 = np.clip(M_1 - f / dF_dM, 0.0001, 0.9999)

    # supersonic M2x (Newton-Raphson)
    M_2x = 3.0 # initial guess
    for _ in range(10):
        term_inner = (2.0 / (gamma + 1.0)) * (1.0 + (gamma - 1.0) / 2.0 * M_2x**2)
        F = (1.0 / M_2x) * term_inner**G
        f = F - A_ratio
        dF_dM = -(1.0 / M_2x**2) * term_inner**G + (1.0 / M_2x) * G * term_inner**(G-1.0) * (2.0 / (gamma + 1.0)) * (gamma - 1.0) * M_2x
        # clip to prevent the solver from wandering into subsonic territory
        M_2x = np.clip(M_2x - f / dF_dM, 1.0001, 15.0)

    # calculate critical pressures
    gamma_ratio = gamma / (gamma - 1.0)
    term_1 = (1.0 + (gamma - 1.0) / 2.0 * M_1**2) ** gamma_ratio
    term_2x = (1.0 + (gamma - 1.0) / 2.0 * M_2x**2) ** gamma_ratio
    
    p_1 = p_C / term_1
    p_2x = p_C / term_2x
    p_2 = p_2x * ((2.0 * gamma * M_2x**2 - (gamma - 1.0)) / (gamma + 1.0))
    
    sqrt_arg = (2.0 + (gamma - 1.0) * M_2x**2) / (2.0 * gamma * M_2x**2 - (gamma - 1.0))
    M_2 = np.sqrt(max(sqrt_arg, 1e-6))
    
    # regime determination
    TOL = 1e-3
    M_t = 1.0 
    flow_regime = "unknown"

    if p_2 >= p_1:
        p_e, M_e, M_t = p_amb, 0.0, 0.0
        flow_regime = "error_p2_p1"
    elif abs(p_amb - p_1) < TOL:
        p_e, M_e = p_amb, M_1
        flow_regime = "choked_subsonic_diverging"
    elif abs(p_amb - p_2) < TOL:
        p_e, M_e = p_amb, M_2
        flow_regime = "shock_at_exit"
    elif p_amb < p_2:
        p_e, M_e = p_2x, M_2x
        flow_regime = "fully_supersonic"
    elif p_2 < p_amb < p_1:
        # M_e is only M_2 at the far end of this range, where the shock reaches the exit
        p_e, M_e = p_amb, M_2 
        flow_regime = "shock_inside"
    elif p_amb > p_1:
        # unchoked: the throat never goes sonic, 
        # so the area ratio is irrelevant here and the flow has to be metered at the exit instead
        p_e, M_e, M_t = p_amb, _subsonic_exit_mach(p_C, p_amb, gamma), 0.0
        flow_regime = "fully_subsonic"
    else:
        p_e, M_e = p_amb, 0.0
        flow_regime = "logic_error"

    # mass flow and thrust
    A_flow, M_flow = (A_t, M_t) if M_t > 0.0 else (A_e, M_e)

    if M_flow > 0.0:
        term_mdot = (1.0 + ((gamma - 1.0) / 2.0) * M_flow**2) ** (-(gamma + 1.0) / (2.0 * (gamma - 1.0)))
        m_dot_n = A_flow * p_C * M_flow * np.sqrt((gamma * W_c) / (R_u * T_c)) * term_mdot
        if flow_regime == "shock_inside":
            M_e = _shocked_exit_mach(m_dot_n, p_amb, A_e, T_c, W_c, gamma, R_u)
        T_e = T_c / (1.0 + ((gamma - 1.0) / 2.0) * M_e**2)
        v_e = M_e * np.sqrt((gamma * R_u * T_e) / W_c)
        F_thrust = rocket_inputs["nozzle_efficiency"] * (rocket_inputs["nozzle_divergence_factor"] * m_dot_n * v_e + (p_e - p_amb) * A_e)
    else:
        m_dot_n, v_e, F_thrust = 0.0, 0.0, 0.0

    return {"m_dot_n": m_dot_n, "F_thrust": max(F_thrust, 0.0), 
            "p_e": p_e, "v_e": v_e, "M_e": M_e, "flow_regime": flow_regime}


def nozzle_residual_blowdown(t: float, state_vector: dict, rocket_inputs: dict, live: dict, constants: dict) -> dict:
    """
    PHASE 5 (purge): Non-Reacting Nozzle Discharge
    v1.6.1: same quasi-1D model as the burning phases, with the frozen W_c and gamma_f and the relaxing T_c
    that the RHS passes in live.
    """
    r_t = rocket_inputs["nozzle_throat_radius"]
    r_e = rocket_inputs["nozzle_exit_radius"]
    return _nozzle_flow(state_vector["p_C"], live["p_amb"], live["T_c"], live["W_c"], live["gamma_f"],
                        math.pi * r_t**2, math.pi * r_e**2, constants["universal_gas_constant"], rocket_inputs)


# helpers

# exit mach of a nozze whose throat never reaches mach 1
# with no sonic throat the area ratio says nothing about the flow. It is set by the rocket's altitude
# returns 0 at p_C = p_amb, and rises to exactly M_1 at the pressure where the throat chokes
def _subsonic_exit_mach(p_C, p_amb, gamma):
    if p_C <= p_amb:
        return 0.0
    m_squared = (2.0 / (gamma - 1.0)) * ((p_C / p_amb) ** ((gamma - 1.0) / gamma) - 1.0)
    return float(min(math.sqrt(max(m_squared, 0.0)), 1.0))

# exit mach with a normal shock somewhere inside the diverging section
# the shock's location and exit mach depend on p_amb. They run from M1 with the shock at the throat to M2 with it in the exit plane. 
# 
def _shocked_exit_mach(m_dot_n, p_amb, A_e, T_c, W_c, gamma, R_u):
    if m_dot_n <= 0.0 or p_amb <= 0.0:
        return 0.0
    R_spec = R_u / W_c
    K = m_dot_n / (p_amb * A_e * math.sqrt(gamma / (R_spec * T_c)))
    M_squared = (-1.0 + math.sqrt(1.0 + 2.0 * (gamma - 1.0) * K * K)) / (gamma - 1.0)
    return float(min(math.sqrt(max(M_squared, 0.0)), 1.0))