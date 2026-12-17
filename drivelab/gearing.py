"""The gear question backwards: what ratio reaches the target, instead of what speed this ratio gives.

The rest of the package runs forwards - you pick a gear ratio and read the speed. The question
someone building the car actually asks is the inverse one, and it does not have a single answer:
top speed is not monotonic in the gear ratio. It rises as the motor comes up to its peak power
point, peaks, and falls away once the ratio is high enough that the motor cannot spin the wheel fast
enough to reach the target at all. So the set of ratios that reach a target speed is an interval, and
the honest answer is the interval, not one number.

This finds that interval by scanning, then refines each end by bisection, and reports the ratio that
reaches the target fastest alongside it. Every number comes from the same `vehicle.simulate` the rest
of the package uses, so the interval is only as trustworthy as the simulation - which is to say it is
a design aid, not a measurement.
"""
from . import vehicle

#: the scan grid for the interval search; coarse, because bisection refines the ends
SCAN = tuple(round(0.5 + 0.5 * k, 2) for k in range(60))

#: the car the demo and the README use, so a gear answer can be read against those numbers
DEMO = {"battery_v": 11.1, "wheel_radius_m": 0.035, "mass_kg": 1.2,
        "current_limit_a": 30.0, "target_speed_mps": 10.0, "t_end": 30.0}


def _top(motor, gear, **car):
    kw = dict(DEMO)
    kw.update(car)
    return vehicle.simulate(motor, gear_ratio=gear, **kw)["simulated_top_speed_kmh"]


def _refine(motor, target, inside, outside, **car):
    """Bisect the edge between a ratio that reaches the target and one that does not."""
    for _ in range(14):
        mid = 0.5 * (inside + outside)
        if _top(motor, mid, **car) >= target:
            inside = mid
        else:
            outside = mid
    return round(inside, 3)


def reach(motor, target_kmh, scan=SCAN, **car):
    """The interval of gear ratios whose top speed reaches ``target_kmh``, and the best ratio in it.

    Returns ``None`` when no ratio on the scan grid reaches the target: the car cannot do it at this
    battery, mass and current limit, and a ratio is not the thing to change.
    """
    speeds = [(g, _top(motor, g, **car)) for g in scan]
    hits = [g for g, s in speeds if s >= target_kmh]
    if not hits:
        return None
    # the feasible set is contiguous on the grid; if it is not, say so rather than picking a piece
    lo_i, hi_i = scan.index(min(hits)), scan.index(max(hits))
    contiguous = all(scan[i] in hits for i in range(lo_i, hi_i + 1))
    # an end that lands on the edge of the grid is not a boundary of the feasible set, only of the
    # scan, so it is reported as open rather than as a number the model produced
    open_below = lo_i == 0
    open_above = hi_i == len(scan) - 1
    lo = (_refine(motor, target_kmh, min(hits), scan[lo_i - 1], **car)
          if not open_below else min(hits))
    hi = (_refine(motor, target_kmh, max(hits), scan[hi_i + 1], **car)
          if not open_above else max(hits))
    best_g, best_speed = max(speeds, key=lambda t: t[1])
    return {
        "target_kmh": target_kmh,
        "gear_min": lo, "gear_max": hi,
        "gear_for_top_speed": best_g, "top_speed_kmh": best_speed,
        "contiguous": contiguous,
        "open_below": open_below, "open_above": open_above,
        "grid_reaches": bool(hits),
        "car": dict(DEMO, **car),
    }


def to_markdown(rep, motor_label, verdict=None):
    if rep is None:
        return ("No gear ratio on the scan grid reaches that speed with this car. Change the battery, "
                "the mass or the current limit instead of the ratio.")
    car = rep["car"]
    span = (("at most %.2f" % rep["gear_max"]) if rep["open_below"] else
            ("at least %.2f" % rep["gear_min"]) if rep["open_above"] else
            ("between %.2f and %.2f" % (rep["gear_min"], rep["gear_max"])))
    lines = ["%s, %.1f V, %.1f kg, %.0f A limit: reaching %.0f km/h needs a gear ratio %s." % (
                 motor_label, car["battery_v"], car["mass_kg"], car["current_limit_a"],
                 rep["target_kmh"], span),
             "",
             "| | gear ratio | top speed there |",
             "| --- | --- | --- |",
             "| reaches the target | %s | %.0f km/h or more |" % (
                 ("at most %.2f" % rep["gear_max"]) if rep["open_below"] else
                 ("at least %.2f" % rep["gear_min"]) if rep["open_above"] else
                 ("%.2f to %.2f" % (rep["gear_min"], rep["gear_max"])), rep["target_kmh"]),
             "| fastest this car goes | %.2f | %.1f km/h |" % (
                 rep["gear_for_top_speed"], rep["top_speed_kmh"])]
    if verdict:
        # the gear answer is only as good as the model it came from, and the audit is what says how
        # good that is: a ratio worked out from a group whose own rows disagree is a ratio about a
        # motor nobody has characterised
        lines.append("")
        lines.append(verdict)
    if not rep["contiguous"]:
        lines.append("")
        lines.append("The feasible ratios are not contiguous on the scan grid, so the interval above "
                     "is the span of the pieces rather than one run of them. That should not happen "
                     "for this model and is reported instead of hidden.")
    return "\n".join(lines)
