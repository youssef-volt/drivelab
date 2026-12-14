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

from . import vehicle

#: the demo's default car, so the numbers here match the ones on the page
DEMO = {"battery_v": 11.1, "gear_ratio": 6.0, "wheel_radius_m": 0.035, "mass_kg": 1.2,
        "current_limit_a": 30.0, "target_speed_mps": 10.0, "t_end": 30.0}

#: standard-error multipliers to visit on each parameter
SIGMAS = (-2, -1, 0, 1, 2)


def motor_from_row(row):
    """The (Ke, R) pair the vehicle simulation needs, from one fit_results row."""
    return {"Ke": row["Ke"], "R_ohm": row["R_mohm"] / 1000.0}


def one(row, ke_mult, r_mult, **car):
    """Simulate the car with Ke and R moved by the given number of standard errors."""
    m = motor_from_row(row)
    ke_se = (row.get("Ke_rel_se") or 0.0) * m["Ke"]
    r_se = (row.get("R_rel_se") or 0.0) * m["R_ohm"]
    moved = {"Ke": m["Ke"] * (1.0 + ke_mult * (ke_se / m["Ke"] if m["Ke"] else 0.0)),
             "R_ohm": m["R_ohm"] * (1.0 + r_mult * (r_se / m["R_ohm"] if m["R_ohm"] else 0.0))}
    kw = dict(DEMO)
    kw.update(car)
    res = vehicle.simulate(moved, **kw)
    return {"ke_mult": ke_mult, "r_mult": r_mult,
            "top_speed_kmh": res["simulated_top_speed_kmh"],
            "t_to_target_s": res.get("simulated_0_to_target_s"),
            "current_at_top_a": res.get("current_at_top_speed_a")}


def report(row, **car):
    """The grid, and the envelope it produces."""
    rows = [one(row, k, r, **car) for k, r in itertools.product(SIGMAS, SIGMAS)]
    tops = [r["top_speed_kmh"] for r in rows]
    times = [r["t_to_target_s"] for r in rows if r["t_to_target_s"] is not None]
    base = next(r for r in rows if r["ke_mult"] == 0 and r["r_mult"] == 0)
    return {
        "motor": row["motor"], "rank": row.get("rank"),
        "Ke_rel_se": row.get("Ke_rel_se"), "R_rel_se": row.get("R_rel_se"),
        "car": dict(DEMO),
        "base": base,
        "top_speed_kmh_min": min(tops), "top_speed_kmh_max": max(tops),
        "top_speed_spread_pct": (max(tops) - min(tops)) / base["top_speed_kmh"] * 100.0,
        "t_to_target_s_min": min(times) if times else None,
        "t_to_target_s_max": max(times) if times else None,
        "rows": rows,
    }


def to_markdown(rep):
    base = rep["base"]
    lines = [
        "%s: Ke known to %.1f%%, R to %.1f%% (one sigma, from the fit's own residual)."
        % (rep["motor"], 100 * (rep["Ke_rel_se"] or 0.0), 100 * (rep["R_rel_se"] or 0.0)),
        "",
        "| | top speed | 0 to %.0f m/s |" % rep["car"]["target_speed_mps"],
        "| --- | --- | --- |",
        "| fitted parameters | %.1f km/h | %s |" % (
            base["top_speed_kmh"],
            "-" if base["t_to_target_s"] is None else "%.2f s" % base["t_to_target_s"]),
        "| across +/- 2 sigma in Ke and R | %.1f to %.1f km/h | %s |" % (
            rep["top_speed_kmh_min"], rep["top_speed_kmh_max"],
            "-" if rep["t_to_target_s_min"] is None else
            "%.2f to %.2f s" % (rep["t_to_target_s_min"], rep["t_to_target_s_max"])),
        "| spread | %.1f%% | |" % rep["top_speed_spread_pct"],
    ]
    return "\n".join(lines)
