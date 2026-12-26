"""The two grade tables in the README, from the simulation that produces them.

Run from the repository root: python3 tools/grade_sweep.py

The tables are hand-written in the README, and hand-written numbers age. This writes the same runs to
results/grade_sweep.json, and tests/test_drivelab.py reads both tables back out of the README and
compares them cell by cell, so a drifted number fails instead of sitting there looking authoritative.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from drivelab import jsonout, vehicle

GRADES = (10.0, 15.0, 20.0, 25.0, 30.0, 40.0)
SETTINGS = {"battery_v": 7.4, "gear_ratio": 8.0, "wheel_radius_m": 0.035, "mass_kg": 6.0,
            "current_limit_a": 30.0, "t_end": 120.0}
THERMAL = {"rth_k_per_w": 2.0, "cth_j_per_k": 8.0, "t_amb_c": 25.0, "t_max_c": 120.0}


def sweep(fit_path="results/fit_results.json"):
    """Run every grade with and without fold-back, on the best-fitting motor."""
    with open(fit_path) as fh:
        best = json.load(fh)["rows"][0]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    rows = []
    for grade in GRADES:
        plain = vehicle.simulate(motor, grade_pct=grade, thermal=THERMAL, **SETTINGS)
        held = vehicle.simulate(motor, grade_pct=grade, thermal=THERMAL, foldback=True, **SETTINGS)
        rows.append({
            "grade_pct": grade,
            "current_at_top_speed_a": plain["current_at_top_speed_a"],
            "winding_end_c": plain["winding_temp_c_end"],
            "overheat_at_s": plain["overheat_at_s"],
            "top_speed_kmh": plain["simulated_top_speed_kmh"],
            "fold_peak_speed_kmh": held["peak_speed_kmh"],
            "fold_top_speed_kmh": held["simulated_top_speed_kmh"],
            "fold_winding_max_c": held["winding_temp_c_max"],
            "foldback_at_s": held["foldback_at_s"],
            "fold_stalled": held["stalled"],
        })
    return {"motor": best["motor"], "settings": SETTINGS, "thermal": THERMAL, "rows": rows}


def main():
    rep = sweep()
    os.makedirs("results", exist_ok=True)
    with open(os.path.join("results", "grade_sweep.json"), "w") as fh:
        jsonout.dump(rep, fh, indent=1)
    print("%-6s %-14s %-14s %-12s %-12s" % ("grade", "current @ top", "winding @ 120 s",
                                            "overheat", "fold: peak/final"))
    for r in rep["rows"]:
        print("%5.0f%% %11.1f A %11.1f C %12s %8.1f / %.1f km/h" % (
            r["grade_pct"], r["current_at_top_speed_a"], r["winding_end_c"],
            "no" if r["overheat_at_s"] is None else "%.1f s" % r["overheat_at_s"],
            r["fold_peak_speed_kmh"], r["fold_top_speed_kmh"]))
    print("")
    print("wrote results/grade_sweep.json (%d grades, %s)" % (len(rep["rows"]), rep["motor"]))


if __name__ == "__main__":
    main()
