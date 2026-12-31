"""
Handles tank physics, active in phases 1 to 5.
"""

from src.backend.unsteady.physics.N2O_properties import N2O_properties as N2O

# the outlet starts drawing vapor when this share of the loaded oxidizer is still liquid, and draws only mixture once BLEND_END is left
BLEND_START = 0.03
BLEND_END = 0.005
BLEND_COMPLETE = 0.99 # blend weight at which the outflow counts as all mixture and phase 4 starts

def _contents(state_vector: dict, rocket_inputs: dict, constants: dict) -> dict:
    """saturated tank contents from the conserved quantities"""
    n_T = max(state_vector["n_T"], 1e-9) # guards the solver's trial steps past an empty tank
    v_T = rocket_inputs["tank_volume"] / n_T
    T_T, x_T = N2O.flash(v_T, state_vector["U_T"] / n_T)
    sat = N2O.saturated(T_T)
    mix = lambda liquid, vapor: (1.0 - x_T) * liquid + x_T * vapor
    return {
        "T_T": T_T, # tank temperature [K]
        "p_T": sat["p"], # tank pressure [Pa]
        "x_T": x_T, # vapor share of the tank's moles [-]
        "m_T": n_T * constants["nitrous_oxide_molar_mass"], # oxidizer in the tank [kg]
        "n_l": (1.0 - x_T) * n_T, # liquid in the tank [mol]
        "n_v": x_T * n_T, # vapor in the tank [mol]
        "v_l": sat["v_l"], # saturated liquid molar volume [m^3/mol]
        "v_v": sat["v_v"], # saturated vapor molar volume [m^3/mol]
        "v_T": v_T, # mean molar volume of the contents [m^3/mol]
        "h_l": sat["h_l"], # saturated liquid molar enthalpy [J/mol]
        "h_T": mix(sat["h_l"], sat["h_v"]), # mean molar enthalpy of the contents [J/mol]
        "s_T": mix(sat["s_l"], sat["s_v"]), # mean molar entropy; constant once only mixture leaves [J/(mol K)]
    }


def liquid_share_of_load(n_l: float, rocket_inputs: dict, constants: dict) -> float:
    """liquid left in the tank as a share of the oxidizer loaded"""
    return n_l * constants["nitrous_oxide_molar_mass"] / rocket_inputs["tank_oxidizer_mass"]

def blend_weight(liquid_share: float) -> float:
    """share of the outlet drawing two-phase mixture rather than liquid, a smoothstep in the liquid left"""
    sigma = min(max((BLEND_START - liquid_share) / (BLEND_START - BLEND_END), 0.0), 1.0)
    return sigma * sigma * (3.0 - 2.0 * sigma)


# phases 1 to 3: the outlet draws liquid, then a blend of liquid and mixture as the level reaches it
def tank_draining_liquid(t: float, state_vector: dict, rocket_inputs: dict, live: dict, constants: dict) -> dict:
    contents = _contents(state_vector, rocket_inputs, constants)
    contents["chi"] = blend_weight(liquid_share_of_load(contents["n_l"], rocket_inputs, constants))
    contents["vapor_switch"] = contents["chi"] - BLEND_COMPLETE
    return contents

# phases 4 and 5: only mixture leaves. Whatever liquid is left is mist and condensate, not a pool over the outlet,
# so the blend weight stays at 1 for the rest of the run
def tank_draining_mixture(t: float, state_vector: dict, rocket_inputs: dict, live: dict, constants: dict) -> dict:
    contents = _contents(state_vector, rocket_inputs, constants)
    contents["chi"] = 1.0
    return contents


################################### JOEL'S MODEL (v1.6.4: back as an option for comparison)
# phases 1 to 3: the same saturated liquid phase, with the outlet drawing liquid alone until the liquid is gone.
# v1.6.8: the switch is at n_l = 0, as in his code (Jean-Philyppe 2023, Section 3.1.2; solve_burn.m). It was at BLEND_END
# of the load, with the leftover liquid lumped into the vapor. Past the switch the flash's vapor share runs just above 1,
# so the liquid share goes negative and the event sees the crossing.
def tank_joel_liquid(t: float, state_vector: dict, rocket_inputs: dict, live: dict, constants: dict) -> dict:
    contents = _contents(state_vector, rocket_inputs, constants)
    contents["chi"] = 0.0
    contents["vapor_switch"] = -liquid_share_of_load(contents["n_l"], rocket_inputs, constants)
    return contents

# phases 4 and 5: Joel's polytropic vapor
def tank_joel_polytropic_vapor(t: float, state_vector: dict, rocket_inputs: dict, live: dict, constants: dict) -> dict:
    """
    From the switch on the tank holds vapor alone, filling it:
        p_T v_v^m = constant,   p_T = Z_v R T_T / v_v,   v_v = V_T / n_T
    with Z_v and m fixed at the switch (Z_v so p_T is continuous there, m = c_p/c_v of the saturated vapor). Together these give T_T = T_v (n_T / n_v)^(m - 1). The switch values (vapor_start_T, _n, _p) arrive with the inputs from the transition into phase 4. The tank's internal energy is still integrated but plays no part here. 
    """
    V_T = rocket_inputs["tank_volume"]
    n_T = max(state_vector["n_T"], 1e-9)
    T_v, n_v, p_v = rocket_inputs["vapor_start_T"], rocket_inputs["vapor_start_n"], rocket_inputs["vapor_start_p"]
    R_u = constants["universal_gas_constant"]
    switch = N2O.saturated(T_v)
    Z_v = p_v * V_T / (n_v * R_u * T_v)
    m = switch["c_p_v"] / switch["c_v_v"]
    T_T = T_v * (n_T / n_v) ** (m - 1.0)
    v_T = V_T / n_T
    p_T = Z_v * R_u * T_T / v_T
    return {
        "T_T": T_T, "p_T": p_T, "x_T": 1.0, "m_T": n_T * constants["nitrous_oxide_molar_mass"],
        "n_l": 0.0, "n_v": n_T, "v_l": switch["v_l"], "v_v": v_T, "v_T": v_T, "h_l": switch["h_l"],
        "h_T": N2O.saturated(N2O.saturation_temperature(p_T))["h_v"], "chi": 1.0, "Z_v": Z_v, "polytropic_exponent": m,
    }
