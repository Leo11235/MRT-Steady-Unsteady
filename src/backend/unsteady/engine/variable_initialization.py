"""
Handles the calculation of the t=0 initial state vector
"""

import json
import re
import math
from pathlib import Path
from src.backend.unsteady.physics.N2O_properties import N2O_properties as N2O
from src.backend.unsteady.physics.CVs.CV1_tank import BLEND_START
_ENGINE_DIR = Path(__file__).resolve().parent
_STATIC_DATA_DIR = _ENGINE_DIR.parent / "static_data"

def initialize_natural_constants_dict():
    """
    Returns a dict of natural constants used throughout the simulation.
    """
    # find and open file
    file = _STATIC_DATA_DIR / "natural_constants.jsonc"
    with open(file, 'r', encoding='utf-8') as f:
        content = f.read()
    # remove comments
    cleaned = re.sub(r'//.*', '', content)
    cleaned = re.sub(r'/\*.*?\*/', '', cleaned, flags=re.DOTALL)
    # parse cleaned file into dict
    constants_dict = json.loads(cleaned)
    return constants_dict


def initialize_state_vector(rocket_inputs: dict, constants_dict: dict) -> dict:
    """
    Initializes the state vector using the tank's ullage factor, ullage volume fraction or internal length.
    """
    # INITIALIZE CV1: tank state variables [n_T, U_T]
    rocket_inputs.update(initialize_tank(rocket_inputs, constants_dict))
    sat = N2O.saturated(rocket_inputs["tank_temperature"])
    n_l = rocket_inputs["tank_liquid_volume"] / sat["v_l"]
    n_v = rocket_inputs["tank_ullage_volume"] / sat["v_v"]
    
    # INITIALIZE CV4: combustion chamber variables [r_f, m_o, m_f, p_C]
    L_f = rocket_inputs["chamber_fuel_length"]
    R_f = rocket_inputs["chamber_fuel_external_radius"]
    
    # get or calculate internal fuel radius
    if "chamber_fuel_internal_radius" in rocket_inputs:
        r_f = rocket_inputs["chamber_fuel_internal_radius"]
    else:
        m_f_tot = rocket_inputs["chamber_fuel_mass"]
        p_f = rocket_inputs["chamber_fuel_density"]
        solid_mass = math.pi * p_f * L_f * R_f**2
        if m_f_tot >= solid_mass:
            raise ValueError(f"Fuel mass {m_f_tot:.3f} kg doesn't fit in the grain: a solid cylinder of this length, diameter and density holds {solid_mass:.3f} kg, and the grain needs a port.")
        r_f = math.sqrt(R_f**2 - m_f_tot/(math.pi*p_f*L_f)) 
        rocket_inputs["chamber_fuel_internal_radius"] = float(r_f)
        
    # the chamber starts full of combustion gas at the launch site's ambient pressure, standing in for the igniter's products
    from src.backend.unsteady.physics.atmosphere.atmosphere import ambient
    from src.backend.unsteady.physics.CEA.CEA_interpolator import CEA_interpolation_lookup
    OF_0 = rocket_inputs.get("initial_chamber_OF", 7.0)
    p_C = ambient(rocket_inputs["launch_site_altitude_asl"], rocket_inputs)["p_amb"]
    # the injector never sees more than the tank pressure less a fixed feed loss
    feed_loss = rocket_inputs.get("feed_pressure_loss", 0.0)
    p_ignite = p_C + rocket_inputs.get("ignition_delta_p", 500000.0)
    if sat["p"] - feed_loss <= p_ignite:
        raise ValueError(f"The tank starts at {sat['p'] / 1e5:.2f} bar" + (f", which the {feed_loss / 1e5:.2f} bar feed loss brings down to {(sat['p'] - feed_loss) / 1e5:.2f} bar at the injector" if feed_loss else "") + f": no more than the {p_ignite / 1e5:.2f} bar the chamber has to reach to ignite (ambient plus ignition_delta_p), so the engine can never start. A warmer tank or a smaller feed loss may fix this.")
    V_C = rocket_inputs["pre_chamber_volume"] + rocket_inputs["post_chamber_volume"] + math.pi * r_f**2 * L_f
    props = CEA_interpolation_lookup(OF_0, p_C)
    T_C_0 = props.T_c * rocket_inputs["chamber_cstar_efficiency"]**2
    m_C_0 = p_C * V_C * props.W_c / (constants_dict["universal_gas_constant"] * T_C_0)
    m_o = m_C_0 * OF_0 / (1.0 + OF_0) # initial oxidizer in the chamber gas
    m_f = m_C_0 / (1.0 + OF_0) # initial fuel in the chamber gas
    
    return {
        'n_T': float(n_l + n_v),
        'U_T': float(n_l * sat["u_l"] + n_v * sat["u_v"]),
        'm_o': m_o,  
        'm_f': m_f,  
        'p_C': p_C,  
        'r_f': r_f,  
        'sx_R': 0.0, 
        'sy_R': rocket_inputs["launch_site_altitude_asl"], 
        'vx_R': 0.0, 
        'vy_R': 0.0  
    }

def initialize_tank(rocket_inputs: dict, constants_dict: dict) -> dict:
    T_T_0 = rocket_inputs["tank_temperature"]
    T_lo, T_hi = N2O.get_N2O_table_bounds()
    if not T_lo <= T_T_0 <= T_hi:
        raise ValueError(f"Tank temperature {T_T_0:.2f} K is outside the N2O property table '{N2O.active_N2O_table()}', which covers {T_lo:.2f} K to {T_hi:.2f} K. Saturated liquid and vapor only coexist between the triple point (182.33 K) and the critical point (309.52 K).")
    sat = N2O.saturated(T_T_0)
    v_l, v_v = sat["v_l"], sat["v_v"]
    m_ox = rocket_inputs["tank_oxidizer_mass"]
    n_tot = m_ox / constants_dict["nitrous_oxide_molar_mass"]
    A_T = math.pi * rocket_inputs["tank_internal_radius"] ** 2

    if "tank_internal_length" in rocket_inputs:
        V_T = A_T * rocket_inputs["tank_internal_length"]
    else:
        f = rocket_inputs.get("tank_ullage_volume_fraction")
        if f is None:
            U = rocket_inputs["tank_ullage_factor"]
            f = U / (1.0 + U)
        # n_l v_l = (1 - f) V_T and n_v v_v = f V_T, with n_l + n_v = n_tot
        V_T = n_tot / ((1.0 - f) / v_l + f / v_v)

    # catch tank being too small/big for the amount of N2O to fit/saturate
    if V_T <= n_tot * v_l:
        raise ValueError(f"Tank cannot hold this much oxidizer! {m_ox:.3f} kg of saturated liquid at {T_T_0:.1f} K occupies {n_tot * v_l * 1e3:.2f} L, but the tank is only {V_T * 1e3:.2f} L.")
    if V_T >= n_tot * v_v:
        raise ValueError(f"Tank is too large for this much oxidizer to be saturated. {m_ox:.3f} kg as pure saturated vapour at {T_T_0:.1f} K occupies {n_tot * v_v * 1e3:.2f} L, less than the tank's {V_T * 1e3:.2f} L, so no liquid phase can exist.")

    # the two phases fill the tank: n_l v_l + n_v v_v = V_T
    n_l = (V_T - n_tot * v_v) / (v_l - v_v)
    V_l = n_l * v_l
    V_v = V_T - V_l
    # with less liquid than the blend's starting share, the outlet would draw vapor from ignition on
    if n_l / n_tot <= BLEND_START:
        raise ValueError(f"Only {n_l / n_tot:.1%} of the {m_ox:.3f} kg of oxidizer would be liquid at {T_T_0:.1f} K in a {V_T * 1e3:.2f} L tank. The model needs at least {BLEND_START:.0%} liquid at the start: the outlet starts drawing vapor below that.")

    return {
        "tank_volume": V_T,
        "tank_liquid_volume": V_l,
        "tank_ullage_volume": V_v,
        "tank_internal_length": V_T / A_T,
        "tank_ullage_factor": V_v / V_l,
        "tank_ullage_volume_fraction": V_v / V_T,
        "tank_dip_tube_length": V_v / A_T,
    }

def compute_rocket_variables(rocket_inputs):
    """
    Used to compute certain rocket variables such as parachute area, injector hole area, etc, used in the rest of the simulation
    """
    rocket_inputs.setdefault("rail_button_height", 0.0)
    # areas
    rocket_inputs["injector_hole_area"] = math.pi * rocket_inputs["injector_hole_radius"] ** 2
    if rocket_inputs["CV_models"]["CV6_trajectory"] != "static_fire": # v1.6.6: a static fire has no airframe or parachutes
        rocket_inputs["drogue_parachute_frontal_area"] = math.pi * rocket_inputs["drogue_parachute_radius"] ** 2
        rocket_inputs["main_parachute_frontal_area"] = math.pi * rocket_inputs["main_parachute_radius"] ** 2
        rocket_inputs["rocket_frontal_area"] = math.pi * rocket_inputs["rocket_outer_radius"] ** 2
    rocket_inputs["nozzle_throat_area"] = math.pi * rocket_inputs["nozzle_throat_radius"] ** 2
    rocket_inputs["nozzle_exit_area"] = math.pi * rocket_inputs["nozzle_exit_radius"] ** 2
    # volumes
    rocket_inputs["pre_chamber_volume"] = math.pi * rocket_inputs["pre_chamber_radius"] ** 2 * rocket_inputs["pre_chamber_length"]
    rocket_inputs["post_chamber_volume"] = math.pi * rocket_inputs["post_chamber_radius"] ** 2 * rocket_inputs["post_chamber_length"]
    # ratios
    if rocket_inputs["nozzle_throat_radius"] > 0:
        rocket_inputs["nozzle_expansion_ratio"] = (rocket_inputs["nozzle_exit_radius"] / rocket_inputs["nozzle_throat_radius"]) ** 2
    # conical divergence loss, from the half-angle or the length of the diverging section (paper, Eq. thrust)
    if "nozzle_divergence_length" in rocket_inputs:
        rocket_inputs["nozzle_divergence_half_angle"] = math.atan(
            (rocket_inputs["nozzle_exit_radius"] - rocket_inputs["nozzle_throat_radius"]) / rocket_inputs["nozzle_divergence_length"])
    rocket_inputs["nozzle_divergence_factor"] = (1.0 + math.cos(rocket_inputs["nozzle_divergence_half_angle"])) / 2.0
    # the rocket leaves the rail when its upper button passes the top, after traveling the rail length less the button's height above the nozzle exit (a static fire has no rail)
    if "rail_length" in rocket_inputs:
        rocket_inputs["rail_guided_length"] = rocket_inputs["rail_length"] - rocket_inputs["rail_button_height"]
    
    return rocket_inputs