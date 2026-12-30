"""
Handles combustion chamber models for the unsteady solver.

All chamber functions return a dictionary containing the state variable derivatives:
    - dr_f_dt [m/s]
    - dm_o_dt [kg/s]
    - dm_f_dt [kg/s]
    - dp_C_dt [Pa/s]

As well as useful diagnostic metrics like O/F ratio, intermediate mass flows, and geometry.
"""

import numpy as np
import math


def _ideal_gas_residual(m_c, p_C, V_c, W_c, T_c, R_u):
    """
    how far the integrated chamber pressure has drifted from the gas it holds, |m_c - p_C V_c W_c / (R T_c)| / m_c.
    p_C is integrated from the differentiated ideal gas law rather than computed from it, so this should stay near the solver tolerance; a growing value means the chamber equations and the CEA slopes disagree.
    """
    return abs(m_c - p_C * V_c * W_c / (R_u * T_c)) / max(m_c, 1e-12)


################################### JOEL'S MODEL
# phases 1, 2, 3: unsteady combustion chamber
def chamber_joel_unsteady(t: float, state_vector: dict, rocket_inputs: dict, live: dict, constants: dict):
    """
    Joel's unsteady combustion chamber model, active throughout all burn phases.
    Assumptions:
        - Quasi-steady chemical equilibrium (CEA properties evaluate instantly at current P and O/F)
        - Uniform 1D radial fuel regression
        - Chamber gas mixture is perfectly mixed
        - m_dot_n has already been computed downstream by the nozzle CV to avoid numerical lag
    """
    
    # unpack values
    r_f = state_vector["r_f"]
    m_o = state_vector["m_o"]
    m_f = state_vector["m_f"]
    p_C = state_vector["p_C"]
    n_dot_ox = live["n_dot_ox"]
    m_dot_n = live["m_dot_n"]
    T_c = live.get("T_c", rocket_inputs.get("tank_temperature", 3000.0))
    W_c = live.get("W_c", 0.029)
    dT_dOF = live.get("dT_dOF", 0.0)
    dW_dOF = live.get("dW_dOF", 0.0)
    dT_dp = live.get("dT_dp", 0.0)
    dW_dp = live.get("dW_dp", 0.0)
    OF = live.get("OF", 7.0)
    chamber_fuel_density = rocket_inputs["chamber_fuel_density"]
    chamber_fuel_length = rocket_inputs["chamber_fuel_length"]
    chamber_regression_rate_a = rocket_inputs["chamber_regression_rate_scaling_constant"]
    chamber_regression_rate_n = rocket_inputs["chamber_regression_rate_exponent"]
    pre_chamber_volume = rocket_inputs["pre_chamber_volume"]
    post_chamber_volume = rocket_inputs["post_chamber_volume"]
    W_o = constants["nitrous_oxide_molar_mass"]
    R_u = constants["universal_gas_constant"]
    
    # avoid division by zero on the first frame before regression starts
    r_f_safe = max(r_f, 1e-10) 
    
    # oxidizer mass flow in
    m_dot_o_in = W_o * n_dot_ox
    
    # fuel regression rate (dr_f/dt)
    dr_f_dt = chamber_regression_rate_a * ((m_dot_o_in) / (np.pi * r_f_safe**2)) ** chamber_regression_rate_n
    
    # fuel mass flow in
    m_dot_f_in = chamber_fuel_density * 2.0 * np.pi * r_f_safe * chamber_fuel_length * dr_f_dt
    # mass flow out
    if m_dot_n > 0.0 and OF > 0.0:
        m_dot_o_out = m_dot_n / (1.0 + 1.0 / OF)
        m_dot_f_out = m_dot_n / (1.0 + OF)
    else:
        m_dot_o_out = 0.0
        m_dot_f_out = 0.0

    # chamber mass storage derivatives
    dm_o_dt = m_dot_o_in - m_dot_o_out
    dm_f_dt = m_dot_f_in - m_dot_f_out
    
    # current chamber volume and its derivative
    V_c = pre_chamber_volume + post_chamber_volume + (np.pi * r_f_safe**2 * chamber_fuel_length)
    dV_c_dt = 2.0 * np.pi * r_f_safe * chamber_fuel_length * dr_f_dt

    # total gas mass inside the chamber and its derivative
    m_c = m_o + m_f
    dm_c_dt = m_dot_o_in + m_dot_f_in - m_dot_n

    # derivative of O/F ratio
    # v1.6.1: threshold lowered from 1e-5 kg; the initial hot charge of a small chamber can hold less fuel than that
    if m_f > 1e-9:
        # v1.6.1: no longer clipped to +-50 /s. The clip was there to tame the empty-chamber start; with the hot
        # initial charge it only made the pressure drift away from the gas mass (up to 60% in fuel-rich configs)
        dOF_dt = (1.0 / m_f) * (dm_o_dt - OF * dm_f_dt)
    else:
        dOF_dt = 0.0
    
    # prevent division-by-near-zero from solver step exploration
    m_c_safe = max(m_c, 1e-9) # v1.6.1: was 1e-4 kg, larger than the hot initial charge of a small chamber
    T_c_safe = max(T_c, 1.0)
    W_c_safe = max(W_c, 1e-3) 

    # chamber pressure derivative (dp_C/dt)
    numerator = (dm_c_dt / m_c_safe) - (dV_c_dt / V_c) + dOF_dt * ((dT_dOF / T_c_safe) - (dW_dOF / W_c_safe))
    thermal_slope_term = dT_dp / T_c_safe
    molar_slope_term = dW_dp / W_c_safe
    denominator = (1.0 / p_C) - thermal_slope_term + molar_slope_term
    dp_C_dt = numerator / denominator

    return {
        "dr_f_dt": dr_f_dt, # rate of change of fuel grain internal radius [m/s]
        "dm_o_dt": dm_o_dt, # rate of change of oxidizer mass in the chamber [kg/s]
        "dm_f_dt": dm_f_dt, # rate of change of fuel mass in the chamber [kg/s]
        "dp_C_dt": dp_C_dt, # rate of change of combustion chamber pressure [Pa/s]
        
        "OF": OF, # instantaneous oxidizer-to-fuel ratio inside the chamber [-]
        "dOF_dt": dOF_dt, # rate of change of O/F ratio [1/s]
        "m_dot_o_in": m_dot_o_in, # oxidizer mass flow rate entering chamber [kg/s]
        "m_dot_f_in": m_dot_f_in, # fuel mass flow rate entering chamber via regression [kg/s]
        "m_dot_o_out": m_dot_o_out, # oxidizer mass flow rate exiting chamber via nozzle [kg/s]
        "m_dot_f_out": m_dot_f_out, # fuel mass flow rate exiting chamber via nozzle [kg/s]
        "m_c": m_c, # total gas mass in the chamber [kg]
        "V_c": V_c, # current chamber volume [m^3]
        "ideal_gas_residual": _ideal_gas_residual(m_c, p_C, V_c, W_c_safe, T_c_safe, R_u), # [-]
        "T_c": T_c, # chamber flame temperature [K]
        "W_c": W_c, # chamber gas molecular weight [kg/mol]

    }

# phase 5 (purge) model for computing non-combusting residual blowdown
def chamber_residual_blowdown(t: float, state_vector: dict, rocket_inputs: dict, live: dict, constants: dict) -> dict:
    """
    PHASE 5: Non-Combusting Residual Blowdown
    Calculates chamber pressure decay using the differentiated ideal gas law, with continuous mass tracking while
    the tank's vapor purges the chamber.
    """
    R_u = constants["universal_gas_constant"]
    W_o = constants["nitrous_oxide_molar_mass"]
    
    # read frozen thermodynamics and dynamic temperature passed down from RHS
    W_c = max(live.get("W_c", 0.025), 1e-3)
    T_C = max(live.get("T_c", 3000.0), 1.0)
    dT_C_dt = live.get("dT_c_dt", 0.0)
    
    # read current state masses (clamped to prevent division by zero)
    m_o = max(state_vector["m_o"], 1e-9)
    m_f = max(state_vector["m_f"], 1e-9)
    m_C = m_o + m_f
    
    # read boundary flows
    n_dot_ox = live.get("n_dot_ox", 0.0) 
    m_dot_in = n_dot_ox * W_o # inflow from injector [kg/s]
    m_dot_out = live.get("m_dot_n", 0.0) # outflow from nozzle [kg/s]
    
    # calculate fixed chamber volume (frozen at burnout)
    r_f = state_vector["r_f"]
    L_f = rocket_inputs["chamber_fuel_length"]
    V_C = rocket_inputs["pre_chamber_volume"] + rocket_inputs["post_chamber_volume"] + math.pi * (r_f**2) * L_f
    
    # MASS DERIVATIVES
    # gas leaves proportionally to its mass fraction in the chamber mixture
    f_o = m_o / m_C
    f_f = m_f / m_C
    
    dm_o_dt = m_dot_in - (m_dot_out * f_o)
    dm_f_dt = 0.0 - (m_dot_out * f_f)
    dm_C_dt = dm_o_dt + dm_f_dt
    
    # PRESSURE DERIVATIVE
    # differentiated ideal gas law: pV = mRT -> dp/dt = (R/WV) * [ (dm/dt)T + m(dT/dt) ]
    dp_C_dt = (R_u / (W_c * V_C)) * (dm_C_dt * T_C + m_C * dT_C_dt)
    
    return {
        "dr_f_dt": 0.0, # Combustion is halted
        "dm_o_dt": dm_o_dt,
        "dm_f_dt": dm_f_dt,
        "dp_C_dt": dp_C_dt,
        "m_c": m_C,
        "V_c": V_C,
        "ideal_gas_residual": _ideal_gas_residual(m_C, state_vector["p_C"], V_C, W_c, T_C, R_u),
    }

