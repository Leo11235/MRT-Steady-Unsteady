"""
Handles ambient atmospheric properties based on the NASA atmospheric model. Accurate to 25km. 
Used by the nozzle (CV5) for pressure regimes and the trajectory (CV6) for aerodynamic drag.
"""

import numpy as np

R_AIR = 287.05 # dry air specific gas constant [J/(kg*K)]
GAMMA_AIR = 1.4

def _standard(h: float) -> tuple[float, float]:
    """NASA standard temperature [K] and pressure [Pa] at h m above sea level"""
    if h < 11000.0:
        # Troposphere
        T = -0.00649 * h + 288.19
        return T, 101290.0 * (T / 288.08) ** 5.256
    if h < 25000.0:
        # Lower Stratosphere
        return 216.69, 22650.0 * np.exp(1.73 - 0.000157 * h)
    # approximation for h >= 25,000m 
    T = 216.69 + 0.00299 * (h - 25000.0)
    return T, 2488.0 * (T / 216.6) ** -11.388

def get_atmosphere_properties(altitude_asl: float, # absolute elevation above sea level [m]
                              launch_site_altitude_asl: float = 0.0, # [m]
                              launch_air_temperature: float | None = None # air temperature at the site on launch day [K]; None: standard
                              ):
    """
    Atmospheric temperature, pressure, density and speed of sound at the current altitude asl
    """
    h = max(altitude_asl, 0.0) # safeguard against negative altitudes
    T, p = _standard(h)

    # a launch-day temperature input shifts the whole curve
    if launch_air_temperature is not None and h < 25000.0:
        T_std_0, p_std_0 = _standard(max(launch_site_altitude_asl, 0.0))
        dT = launch_air_temperature - T_std_0
        if h < 11000.0:
            T = T + dT
            p = p_std_0 * (T / launch_air_temperature) ** 5.256
        else:
            T_11 = _standard(11000.0 - 1e-9)[0] + dT
            p_11 = p_std_0 * (T_11 / launch_air_temperature) ** 5.256
            T = 216.69 + dT
            p = p_11 * np.exp(-0.000157 * (h - 11000.0) * 216.69 / T)

    return {
        "T_amb": T, # Ambient temperature [K]
        "p_amb": p, # Ambient pressure [Pa]
        "rho_amb": p / (R_AIR * T), # Ambient density [kg/m^3], ideal gas law for air
        "c_amb": float(np.sqrt(GAMMA_AIR * R_AIR * T)), # speed of sound [m/s]
    }

def ambient(altitude_asl: float, rocket_inputs: dict) -> dict:
    """the atmosphere a run sees: its launch site and launch-day temperature"""
    return get_atmosphere_properties(altitude_asl, rocket_inputs["launch_site_altitude_asl"], rocket_inputs.get("launch_air_temperature"))
