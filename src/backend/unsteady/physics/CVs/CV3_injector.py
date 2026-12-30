"""
Handles injector flow models for the unsteady solver.

The outlet feeds the injector two streams in proportions set by the tank's blend weight (CV1): saturated liquid, and two-phase mixture with the tank's mean properties. Each injector function returns
    - n_dot_ox [mol/s]: total oxidizer molar flow, after the valve
    - H_dot_ox [W]: enthalpy flow leaving the tank with it, n_dot_l h_l + n_dot_mix h_T
    - p_run [Pa]: run-line pressure at the injector inlet
Every flux G below is a mass flow per unit of effective injector area Cd N A, in kg/(m^2 s).
"""

import math
from scipy.optimize import minimize_scalar
from src.backend.unsteady.physics.N2O_properties import N2O_properties as N2O

# below this pressure drop across the injector the flow is replaced by a quadratic through the origin
DP_TRANSITION = 1.0e4 # [Pa]


def run_line_pressure(p_T: float, p_C: float, rocket_inputs: dict) -> float:
    """pressure at the injector inlet: tank pressure less the feed system's loss, given either way"""
    if "feed_pressure_loss_fraction" in rocket_inputs:
        return p_T - rocket_inputs["feed_pressure_loss_fraction"] * (p_T - p_C)
    return p_T - rocket_inputs["feed_pressure_loss"]


def _injector_flows(G_liquid, G_mixture, p_u: float, p_C: float, rocket_inputs: dict, live: dict, constants: dict) -> dict:
    """
    Molar flows of the two streams from their flux functions G(p_u, p_d), with the valve and the small-drop
    quadratic applied. The flux functions are only evaluated for streams the blend weight lets through.
    """
    chi = live["chi"]
    delta_p = p_u - p_C
    if delta_p <= 0.0:
        G_l = G_v = 0.0
    else:
        # below the transition, evaluate at a drop of DP_TRANSITION and scale by a quadratic that matches a square-root law's value and slope there
        p_d = p_C if delta_p >= DP_TRANSITION else p_u - DP_TRANSITION
        scale = 1.0 if delta_p >= DP_TRANSITION else (delta_p / DP_TRANSITION) * (1.5 - 0.5 * delta_p / DP_TRANSITION)
        G_l = (1.0 - chi) * G_liquid(p_u, p_d) * scale if chi < 1.0 else 0.0
        G_v = chi * G_mixture(p_u, p_d) * scale if chi > 0.0 else 0.0

    W_o = constants["nitrous_oxide_molar_mass"]
    area = (live["valve_open_fraction"] * rocket_inputs["injector_discharge_coefficient"]
            * rocket_inputs["injector_number_of_holes"] * rocket_inputs["injector_hole_area"])
    n_dot_l = area * G_l / W_o
    n_dot_mix = area * G_v / W_o
    return {
        "n_dot_ox": n_dot_l + n_dot_mix, # oxidizer molar flow rate [mol/s]
        "n_dot_ox_liquid": n_dot_l, # of which drawn as liquid [mol/s]
        "n_dot_ox_mixture": n_dot_mix, # of which drawn as two-phase mixture [mol/s]
        "H_dot_ox": n_dot_l * live["h_l"] + n_dot_mix * live["h_T"], # enthalpy flow leaving the tank [W]
        "p_run": p_u, # run-line pressure [Pa]
        "delta_p": delta_p, # pressure drop across the injector [Pa]
    }


def _spi_flux(v: float, W_o: float):
    """single-phase incompressible flux at molar volume v: sqrt(2 rho (p_u - p_d))"""
    rho = W_o / v
    return lambda p_u, p_d: math.sqrt(2.0 * rho * (p_u - p_d))


def hem_flux(h_u: float, p_u: float, p_d: float, W_o: float) -> float:
    """
    Homogeneous equilibrium flux with choking 
    
    The fluid enters at pressure p_u with molar enthalpy h_u, expands isentropically in equilibrium, and leaves at p_d or at the critical pressure p*, whichever is higher. The outlet is searched by its saturation temperature rather than its pressure: the two rise together, and the table is indexed by temperature.
    """
    T_u = N2O.saturation_temperature(p_u)
    inlet = N2O.saturated(T_u)
    x_u = min(max((h_u - inlet["h_l"]) / (inlet["h_v"] - inlet["h_l"]), 0.0), 1.0)
    s_u = inlet["s_l"] + x_u * (inlet["s_v"] - inlet["s_l"])

    def flux(T_d):
        out = N2O.saturated(T_d)
        x_d = min(max((s_u - out["s_l"]) / (out["s_v"] - out["s_l"]), 0.0), 1.0)
        h_d = out["h_l"] + x_d * (out["h_v"] - out["h_l"])
        v_d = out["v_l"] + x_d * (out["v_v"] - out["v_l"])
        return W_o / v_d * math.sqrt(2.0 * max(h_u - h_d, 0.0) / W_o)

    # choked flux: the peak of G over outlet states between the bottom of the table and the inlet
    T_min, _ = N2O.get_N2O_table_bounds()
    peak = minimize_scalar(lambda T: -flux(T), bounds=(T_min, T_u), method="bounded", options={"xatol": 1e-6})
    T_star = peak.x
    T_d = N2O.saturation_temperature(p_d)
    return flux(T_d) if T_d > T_star else -peak.fun


################################### JOEL'S MODEL
def injector_spi(t: float, state_vector: dict, rocket_inputs: dict, live: dict, constants: dict) -> dict:
    """
    Single-phase incompressible (SPI) flow, applied to each stream at that stream's density.
    With Joel's tank (CV1 joel_polytropic) the blend weight steps from 0 to 1, so this is his liquid-then-vapor SPI.
    Assumptions:
        - each stream is incompressible through the orifice, at the saturated liquid volume or at the tank's mean volume
        - the valve scales the fully open flow
        - no flow when the pressure drop is zero or negative
    """
    W_o = constants["nitrous_oxide_molar_mass"]
    p_C = state_vector["p_C"]
    p_u = run_line_pressure(live["p_T"], p_C, rocket_inputs)
    return _injector_flows(_spi_flux(live["v_l"], W_o), _spi_flux(live["v_T"], W_o), p_u, p_C, rocket_inputs, live, constants)


################################### NEW MODEL (v1.6.4)
def injector_nhne(t: float, state_vector: dict, rocket_inputs: dict, live: dict, constants: dict) -> dict:
    """
    Dyer's non-homogeneous non-equilibrium (NHNE) flux for the liquid stream, HEM with choking for the mixture stream
    Assumptions:
        - quasi-steady flow, no heat or work exchanged between the tank and the injector
        - the liquid has no time to boil before the injector: the single-phase part uses its density at T_T, and its vapor pressure is the tank pressure
        - the flux lies between the SPI and HEM limits, weighted by kappa = sqrt((p_u - p_C)/(p_v - p_C))
        - the mixture drawn from the tank flows as a two-phase equilibrium fluid (HEM alone)
    """
    W_o = constants["nitrous_oxide_molar_mass"]
    p_T, p_C = live["p_T"], state_vector["p_C"]
    p_u = run_line_pressure(p_T, p_C, rocket_inputs)
    G_spi = _spi_flux(live["v_l"], W_o)

    def G_liquid(p_u, p_d):
        kappa = math.sqrt((p_u - p_d) / max(p_T - p_d, p_u - p_d))
        return (kappa * G_spi(p_u, p_d) + hem_flux(live["h_l"], p_u, p_d, W_o)) / (1.0 + kappa)

    def G_mixture(p_u, p_d):
        return hem_flux(live["h_T"], p_u, p_d, W_o)

    return _injector_flows(G_liquid, G_mixture, p_u, p_C, rocket_inputs, live, constants)
