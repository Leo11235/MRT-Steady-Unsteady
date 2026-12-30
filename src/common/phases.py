"""
Phase vocabulary for the unsteady simulator
Used by plotting and UI
"""

from __future__ import annotations


# v1.6.3: renumbered. The blend between liquid and vapor blowdown is its own phase (3), vapor blowdown is 4, the
# purge (old 4a) is 5, and the flight phases moved up by one. Old 4c (dry blowdown) is gone: no event reached it.
PHASE_ORDER = ["phase_1", "phase_2", "phase_3", "phase_4", "phase_5", "phase_6", "phase_7", "phase_8"]

PHASE_COLORS = {
    "phase_1": "#e63946",
    "phase_2": "#f4a261",
    "phase_3": "#f3c623",
    "phase_4": "#a7c957",
    "phase_5": "#9d4edd",
    "phase_6": "#2a9d8f",
    "phase_7": "#118ab2",
    "phase_8": "#073b4c",
}

# colon-separated (saves space in the per-phase table)
PHASE_LABELS = {
    "phase_1": "1: Ignition",
    "phase_2": "2: Liquid blowdown",
    "phase_3": "3: Liquid-vapor blend",
    "phase_4": "4: Vapor blowdown",
    "phase_5": "5: Vapor purge",
    "phase_6": "6: Coast",
    "phase_7": "7: Drogue descent",
    "phase_8": "8: Main descent",
}

BURN_PHASES = {"phase_1", "phase_2", "phase_3", "phase_4", "phase_5"}
COMBUSTION_PHASES = BURN_PHASES - {"phase_5"} # the grain is burning; the purge only vents the chamber
DESCENT_PHASES = {"phase_6", "phase_7", "phase_8"}


# results files written before v1.6.3 use the old numbers (4c had no successor and is left alone)
_PRE_163_NAMES = {"phase_3": "phase_4", "phase_4a": "phase_5", "phase_5": "phase_6", "phase_6": "phase_7", "phase_7": "phase_8"}

def upgrade_phase_names(results: dict) -> dict:
    """
    Rename the phases of an unsteady results file written before v1.6.3, in place, so an old run's coast is not labelled as the new phase 5 (the purge). Returns the same dict. Files from v1.6.3 on, and steady files, are left untouched. Call it once, on freshly parsed JSON: the loaders (UI, plots, PDF report) each do.
    """
    version = str((results.get("metadata") or {}).get("program_version") or "0")
    try:
        if tuple(int(part) for part in version.split(".")[:3]) >= (1, 6, 3):
            return results
    except ValueError:
        return results # not a version string this code wrote; leave the file as it is
    data = results.get("data")
    if isinstance(data, dict) and isinstance(data.get("phase"), list):
        data["phase"] = [_PRE_163_NAMES.get(p, p) for p in data["phase"]]
    performance = results.get("performance")
    if isinstance(performance, dict) and isinstance(performance.get("by_phase"), dict):
        performance["by_phase"] = {_PRE_163_NAMES.get(k, k): v for k, v in performance["by_phase"].items()}
    return results
