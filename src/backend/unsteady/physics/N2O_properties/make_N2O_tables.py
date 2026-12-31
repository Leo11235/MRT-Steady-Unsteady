"""
Builds the saturated N2O property tables in src/backend/unsteady/static_data/N2O_tables. 
Not imported by the simulation; run it by hand if a table ever needs regenerating:
    python -m src.backend.unsteady.physics.N2O_properties.make_N2O_tables
Generates lemmon_span.json (Lemmon & Span (2006) Helmholtz equation of state for N2O) and perry.json (used prior to v1.7, Perry's correlations for p_sat and v_l and Joel's N2O table, see Jean-Philyppe 2023, Appendix A)
Both use (h = 200 kJ/kg, s = 1 kJ/(kg K) for saturated liquid at 0 C) as a reference state (same as NIST's default for N2O), so energies can be compared. Using either table shouldn't drastically change results, but the Lemmon & Span (2006) has more data. 
"""

import json, math, re
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parents[2] / "static_data" / "N2O_tables"

# uniform grid from the triple point to just below the critical point (309.52 K)
T_MIN, T_STEP = 182.33, 0.05
N_POINTS = {"lemmon_span": 2544, "perry": 2454} # last points 309.48 K and 304.98 K
COLUMNS = ["p", "v_l", "v_v", "u_l", "u_v", "h_l", "h_v", "s_l", "s_v", "c_p_v", "c_v_v", "Z"]
UNITS = {"T": "K", "p": "Pa", "v_l": "m^3/mol", "v_v": "m^3/mol", "u_l": "J/mol", "u_v": "J/mol", "h_l": "J/mol", "h_v": "J/mol", "s_l": "J/(mol K)", "s_v": "J/(mol K)", "c_p_v": "J/(mol K)", "c_v_v": "J/(mol K)", "Z": "-"}


####################################################################################################
# Lemmon & Span (2006), J. Chem. Eng. Data 51, 785-850. Short-form 12-term residual part.
####################################################################################################
R_EOS = 8.314472 # J/(mol K), the gas constant the EOS was fitted with
T_RED, RHO_RED = 309.52, 10270.0 # K, mol/m^3
# ideal-gas part: alpha0 = ln(delta) + A1 + A2 tau + C0 ln(tau) + sum v_k ln(1 - exp(-u_k tau))
A1, A2, C0 = -4.4262736272, 4.3120475243, 2.5
V_PE = [2.1769, 1.6145, 0.48393]
U_PE = [2.839881106229, 7.663478935125356, 17.598216593435]
# residual part: alphar = sum n_i delta^d_i tau^t_i exp(-delta^l_i), with no exponential where l_i = 0
N_R = [0.88045, -2.4235, 0.38237, 0.068917, 0.00020367, 0.13122, 0.46032, -0.0036985, -0.23263, -0.00042859, -0.04281, -0.023038]
T_R = [0.25, 1.25, 1.5, 0.25, 0.875, 2.375, 2.0, 2.125, 3.5, 6.5, 4.75, 12.5]
D_R = [1, 1, 1, 3, 7, 1, 2, 5, 1, 1, 4, 2]
L_R = [0, 0, 0, 0, 0, 1, 1, 1, 2, 2, 2, 3]

# residual Helmholtz energy and the derivatives the properties need
def _alphar(delta, tau):
    a = a_d = a_dd = a_t = a_tt = a_dt = 0.0
    for n, t, d, l in zip(N_R, T_R, D_R, L_R):
        e = math.exp(-delta**l) if l else 1.0
        term = n * delta**d * tau**t * e
        # d/d(delta) of delta^d exp(-delta^l), divided by the term, times delta
        g = d - l * delta**l if l else d
        dg = -l * l * delta**l if l else 0.0 # delta * d(g)/d(delta)
        a += term
        a_d += term * g / delta
        a_dd += term * (g * (g - 1.0) + dg) / delta**2
        a_t += term * t / tau
        a_tt += term * t * (t - 1.0) / tau**2
        a_dt += term * g * t / (delta * tau)
    return a, a_d, a_dd, a_t, a_tt, a_dt


# tau-derivatives of the ideal-gas part (it has no delta dependence apart from ln delta)
def _alpha0_tau(tau):
    a0 = A1 + A2 * tau + C0 * math.log(tau)
    a0_t = A2 + C0 / tau
    a0_tt = -C0 / tau**2
    for v, u in zip(V_PE, U_PE):
        e = math.exp(-u * tau)
        a0 += v * math.log(1.0 - e)
        a0_t += v * u * e / (1.0 - e)
        a0_tt -= v * u * u * e / (1.0 - e)**2
    return a0, a0_t, a0_tt

# all single-phase properties at molar density rho [mol/m^3] and temperature T
def eos_state(rho, T):
    delta, tau = rho / RHO_RED, T_RED / T
    a, a_d, a_dd, a_t, a_tt, a_dt = _alphar(delta, tau)
    a0, a0_t, a0_tt = _alpha0_tau(tau)
    RT = R_EOS * T
    p = rho * RT * (1.0 + delta * a_d)
    u = RT * tau * (a0_t + a_t)
    h = u + RT * (1.0 + delta * a_d)
    s = R_EOS * (tau * (a0_t + a_t) - math.log(delta) - a0 - a)
    cv = -R_EOS * tau**2 * (a0_tt + a_tt)
    cp = cv + R_EOS * (1.0 + delta * a_d - delta * tau * a_dt)**2 / (1.0 + 2.0 * delta * a_d + delta**2 * a_dd)
    g = RT * (1.0 + math.log(delta) + a0 + a + delta * a_d) # Gibbs energy
    dp_drho = RT * (1.0 + 2.0 * delta * a_d + delta**2 * a_dd)
    return {"p": p, "u": u, "h": h, "s": s, "cv": cv, "cp": cp, "g": g, "dp_drho": dp_drho}

# starting guesses from the ancillary equations shipped with the EOS (good to ~0.7%)
def _ancillary_densities(T):
    theta = 1.0 - T / T_RED
    nl = [2.248014962727216, 1354.8814407985476, -227009237.43183637, 312935961.0720787, -139155040.7743576, 295107831.0429585]
    tl = [0.374, 6.796, 13.027, 13.205, 14.362, 18.638]
    nv = [-3.439484106428665, -35.87348642351084, 98.43310989645504, -173.87569213455475, 30857.724063434925, -31916.967231256218]
    tv = [0.428, 2.405, 3.115, 4.433, 8.312, 8.395]
    rho_l = RHO_RED * (1.0 + sum(n * theta**t for n, t in zip(nl, tl)))
    rho_v = RHO_RED * math.exp(T_RED / T * sum(n * theta**t for n, t in zip(nv, tv)))
    return rho_l, rho_v

# liquid and vapor densities with equal pressure and Gibbs energy
def saturation(T, tol=1e-10):
    rho_l, rho_v = _ancillary_densities(T)
    for _ in range(100):
        L, V = eos_state(rho_l, T), eos_state(rho_v, T)
        f1, f2 = L["p"] - V["p"], L["g"] - V["g"]
        # dg/drho = (1/rho) dp/drho at constant T
        j11, j12 = L["dp_drho"], -V["dp_drho"]
        j21, j22 = L["dp_drho"] / rho_l, -V["dp_drho"] / rho_v
        det = j11 * j22 - j12 * j21
        d_l = (f1 * j22 - f2 * j12) / det
        d_v = (j11 * f2 - j21 * f1) / det
        rho_l, rho_v = rho_l - d_l, rho_v - d_v
        if abs(d_l) < tol * rho_l and abs(d_v) < tol * rho_v:
            return rho_l, rho_v, eos_state(rho_l, T), eos_state(rho_v, T)
    raise RuntimeError(f"saturation did not converge at {T} K")


def lemmon_span_row(T):
    rho_l, rho_v, L, V = saturation(T)
    p = 0.5 * (L["p"] + V["p"])
    return {"p": p, "v_l": 1.0 / rho_l, "v_v": 1.0 / rho_v, "u_l": L["u"], "u_v": V["u"], "h_l": L["h"], "h_v": V["h"], "s_l": L["s"], "s_v": V["s"], "c_p_v": V["cp"], "c_v_v": V["cv"], "Z": p / (rho_v * R_EOS * T)}


####################################################################################################
# Perry / Joel property set (v1.6 and earlier)
####################################################################################################
R_U_OLD = 8.314462618 # the gas constant for Z

def _load_joel_table():
    text = (OUT_DIR / "joel_appendix_A.jsonc").read_text(encoding="utf-8")
    text = re.sub(r"/\*.*?\*/", "", re.sub(r"//.*", "", text), flags=re.DOTALL)
    raw = json.loads(text)
    # the file is in kJ and kmol for some columns
    conv = {"v_v": 1e-3, "u_l": 1e3, "h_l": 1e3, "u_v": 1e3, "h_v": 1e3, "c_v_v": 1e3, "c_p_v": 1e3}
    return {k: [x * conv[k] for x in raw[k]] for k in conv} | {"T": raw["T"]}

# linear between table points, held at the last value past the end of a short column
def _linear(Ts, ys, T):
    T = min(T, Ts[len(ys) - 1])
    i = max(1, min(len(ys) - 1, next(k for k, Tk in enumerate(Ts) if Tk >= T)))
    w = (T - Ts[i - 1]) / (Ts[i] - Ts[i - 1])
    return (1.0 - w) * ys[i - 1] + w * ys[i]

def perry_p(T):
    return math.exp(96.512 - 4045.0 / T - 12.277 * math.log(T) + 2.886e-5 * T**2)

def perry_v_l(T):
    return 0.27244 ** (1.0 + (1.0 - T / 309.57) ** 0.2882) / 2.781 / 1000.0 # m^3/mol

def perry_rows(Ts):
    joel = _load_joel_table()
    rows = []
    for T in Ts:
        row = {"p": perry_p(T), "v_l": perry_v_l(T)}
        for k in ("v_v", "u_l", "u_v", "h_l", "h_v", "c_p_v", "c_v_v"):
            row[k] = _linear(joel["T"], joel[k], T)
        row["Z"] = row["p"] * row["v_v"] / (R_U_OLD * T)
        rows.append(row)
    # entropy along the saturation line, trapezoidal in T. 
    # anchored to the Lemmon-Span liquid at the triple point so the two tables share a reference
    rows[0]["s_l"] = lemmon_span_row(Ts[0])["s_l"]
    for i in range(1, len(rows)):
        a, b = rows[i - 1], rows[i]
        dh, dp = b["h_l"] - a["h_l"], b["p"] - a["p"]
        v_mid, T_mid = 0.5 * (a["v_l"] + b["v_l"]), 0.5 * (Ts[i - 1] + Ts[i])
        b["s_l"] = a["s_l"] + (dh - v_mid * dp) / T_mid
    for T, row in zip(Ts, rows):
        row["s_v"] = row["s_l"] + (row["h_v"] - row["h_l"]) / T
    return rows

############
def _write(name, Ts, rows, source):
    table = {"source": source, "units": UNITS, "T_min": T_MIN, "T_step": T_STEP, "n_points": len(Ts), "columns": {c: [float(f"{r[c]:.12g}") for r in rows] for c in COLUMNS}}
    (OUT_DIR / name).write_text(json.dumps(table, separators=(",", ":")), encoding="utf-8")


def main():
    grid = lambda name: [round(T_MIN + i * T_STEP, 10) for i in range(N_POINTS[name])]
    Ts = grid("lemmon_span")
    _write("lemmon_span.json", Ts, [lemmon_span_row(T) for T in Ts], "Lemmon & Span (2006) Helmholtz EOS for N2O")
    Ts = grid("perry")
    _write("perry.json", Ts, perry_rows(Ts), "Perry correlations for p_sat and v_l, Jean-Philyppe (2023) Appendix A for the rest")


if __name__ == "__main__":
    main()
