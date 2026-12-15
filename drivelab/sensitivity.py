"""What the fit's own uncertainty does to the car numbers.

The repository has two halves and they meet at one point: a fitted motor goes into a vehicle
simulation, and the simulation's outputs are quoted as if the motor were known. It is not. The fit is
linear in (R, Ke, V0), so its standard errors come straight out of the least-squares covariance, and
those errors are large for most motors in this dataset: the median group pins Ke to about nine
percent and R to about thirty.

This module pushes those errors through the vehicle simulation instead of leaving the reader to guess.
Ke and R are moved by one and two standard errors in a grid, the same car is simulated at every point,
and the spread of the outputs is reported. What it answers is the question a reviewer asks first:
given how well the motor is known, how many digits of the car's top speed are real?
"""
import itertools
import math

from . import vehicle

#: the demo's default car, so the numbers here match the ones on the page
DEMO = {"battery_v": 11.1, "gear_ratio": 6.0, "wheel_radius_m": 0.035, "mass_kg": 1.2,
        "current_limit_a": 30.0, "target_speed_mps": 10.0, "t_end": 30.0}

#: standard-error multipliers to visit on each parameter
SIGMAS = (-2, -1, 0, 1, 2)


def motor_from_row(row):
    """The (Ke, R) pair the vehicle simulation needs, from one fit_results row."""
    return {"Ke": row["Ke"], "R_ohm": row["R_mohm"] / 1000.0}


def _relative_errors(row):
    values = (row.get("Ke_rel_se"), row.get("R_rel_se"))
    if any(x is None or not math.isfinite(x) or x < 0 for x in values):
        raise ValueError("both fit standard errors must be known and nonnegative")
    return values


def one(row, ke_mult, r_mult, **car):
    """Simulate a physical grid point, or record why it was not simulated."""
    m = motor_from_row(row)
    ke_se, r_se = _relative_errors(row)
    moved = {"Ke": m["Ke"] * (1.0 + ke_mult * ke_se),
             "R_ohm": m["R_ohm"] * (1.0 + r_mult * r_se)}
    point = {"ke_mult": ke_mult, "r_mult": r_mult, **moved}
    if any(not math.isfinite(v) or v <= 0 for v in moved.values()):
        return {**point, "status": "excluded_nonphysical", "top_speed_kmh": None,
                "t_to_target_s": None, "current_at_top_a": None}
    res = vehicle.simulate(moved, **dict(DEMO, **car))
    return {**point, "status": "simulated",
            "top_speed_kmh": res["simulated_top_speed_kmh"],
            "t_to_target_s": res.get("simulated_0_to_target_s"),
            "current_at_top_a": res.get("current_at_top_speed_a")}


def report(row, **car):
    """The physical part of the grid and its simulated envelope, not a confidence interval."""
    rows = [one(row, k, r, **car) for k, r in itertools.product(SIGMAS, SIGMAS)]
    simulated = [r for r in rows if r["status"] == "simulated"]
    tops = [r["top_speed_kmh"] for r in simulated]
    times = [r["t_to_target_s"] for r in simulated if r["t_to_target_s"] is not None]
    base = next(r for r in rows if r["ke_mult"] == 0 and r["r_mult"] == 0)
    if base["status"] != "simulated":
        raise ValueError("the fitted Ke and resistance must both be positive and finite")
    return {
        "motor": row["motor"], "rank": row.get("rank"),
        "Ke_rel_se": row.get("Ke_rel_se"), "R_rel_se": row.get("R_rel_se"),
        "car": dict(DEMO, **car), "base": base,
        "grid_points_simulated": len(simulated), "grid_points_excluded_nonphysical": len(rows) - len(simulated),
        "grid_points_reaching_target": len(times),
        "top_speed_kmh_min": min(tops), "top_speed_kmh_max": max(tops),
        "top_speed_spread_pct": (max(tops) - min(tops)) / base["top_speed_kmh"] * 100.0
        if base["top_speed_kmh"] > 0 else None,
        "t_to_target_s_min": min(times) if times else None,
        "t_to_target_s_max": max(times) if times else None,
        "rows": rows,
    }


def to_markdown(rep):
    base = rep["base"]
    lines = [
        "%s: Ke known to %.1f%%, R to %.1f%% (one sigma, from the fit's own residual)."
        % (rep["motor"], 100 * rep["Ke_rel_se"], 100 * rep["R_rel_se"]),
        "",
        "| | top speed | 0 to %g m/s |" % rep["car"]["target_speed_mps"],
        "| --- | --- | --- |",
        "| fitted parameters | %.1f km/h | %s |" % (
            base["top_speed_kmh"],
            "-" if base["t_to_target_s"] is None else "%.2f s" % base["t_to_target_s"]),
        "| physical points in the +/- 2 sigma grid | %.1f to %.1f km/h | %s |" % (
            rep["top_speed_kmh_min"], rep["top_speed_kmh_max"],
            "-" if rep["t_to_target_s_min"] is None else
            "%.2f to %.2f s" % (rep["t_to_target_s_min"], rep["t_to_target_s_max"])),
        "| spread | %s | |" % ("n/a" if rep["top_speed_spread_pct"] is None else
                                 "%.1f%%" % rep["top_speed_spread_pct"]),
        "",
        "Simulated %d/%d points; excluded %d with nonpositive or nonfinite Ke or resistance."
        % (rep["grid_points_simulated"], len(rep["rows"]), rep["grid_points_excluded_nonphysical"]),
        "Target reached by %d/%d physical points. Time range is for those that reached it."
        % (rep["grid_points_reaching_target"], rep["grid_points_simulated"]),
        "This grid is a sensitivity check, not a confidence interval.",
    ]
    return "\n".join(lines)
