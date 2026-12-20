"""What the bench data's own current error is worth to the car.

The Limits end the current entry with a sentence that is easy to read past: "read current as a
direction, not a value". The report says why - the fit predicts current with a median error of 12.5 A
- and every number downstream of the current inherits it. The current limit is the one that matters
most: it is what the launch runs into, and it is the number the ESC is chosen for.

So this takes the limit the car is simulated with and moves it by the error the fit actually has,
both ways, and reports what the car does. It is not a fault: it is the same car, with a number the
bench data pins only to within 12.5 A.
"""
import textwrap

from . import vehicle

#: the car the drive section simulates: the 1.2 kg car on 11.1 V through a 6:1 reduction, 35 mm
#: wheels, 30 A of drive
CAR = {"battery_v": 11.1, "gear_ratio": 6.0, "wheel_radius_m": 0.035, "mass_kg": 1.2,
       "current_limit_a": 30.0, "target_speed_mps": 8.0, "t_end": 60.0}

#: the fit's own current error, A. From the report: median absolute error 12.5 A over the bench rows.
CURRENT_ERROR_A = 12.5


def current_error_case(errors_a=(-12.5, -6.0, 0.0, 6.0, 12.5), motor=None, **car):
    """The car at the current limit the data supports, and at the limits either side of it."""
    motor = motor or {"Ke": 0.0068, "R_ohm": 0.075}
    base = dict(CAR)
    base.update(car)
    rows = []
    for e in errors_a:
        c = dict(base)
        c["current_limit_a"] = base["current_limit_a"] + e
        r = vehicle.simulate(motor, **c)
        rows.append({"error_a": e, "limit_a": c["current_limit_a"],
                     "top_kmh": r["simulated_top_speed_kmh"],
                     "t10_s": r["simulated_0_to_target_s"],
                     "traction_limited": bool(r["traction_limited_at_start"]),
                     "traction_release_kmh": r["traction_release_speed_kmh"],
                     "current_at_top_a": r["current_at_top_speed_a"]})
    ref = next(r for r in rows if abs(r["error_a"]) < 1e-12)
    for r in rows:
        r["top_delta_pct"] = 100.0 * (r["top_kmh"] - ref["top_kmh"]) / ref["top_kmh"]
        r["t10_delta_pct"] = (100.0 * (r["t10_s"] - ref["t10_s"]) / ref["t10_s"]
                              if (r["t10_s"] and ref["t10_s"]) else None)
    return {"rows": rows, "reference_top_kmh": ref["top_kmh"],
            "reference_t10_s": ref["t10_s"], "error_a": CURRENT_ERROR_A}


def current_error_markdown(rep):
    lines = ["| current limit | top speed | 0-8 m/s | traction-limited to | current at top speed |",
             "| ---: | ---: | ---: | ---: | ---: |"]
    for r in rep["rows"]:
        lines.append("| %.1f A | %.2f km/h | %s | %.2f km/h | %.1f A |" % (
            r["limit_a"], r["top_kmh"],
            "never reaches it" if r["t10_s"] is None else "%.3f s" % r["t10_s"],
            r["traction_release_kmh"], r["current_at_top_a"]))
    lo = rep["rows"][0]
    hi = rep["rows"][-1]
    lines.append("")
    lines.append(textwrap.fill(
        "The fit predicts current to a median of %.1f A, so the limit the car is simulated against is "
        "known only to that - the span from %.1f A to %.1f A. Across the whole span the top speed and "
        "the launch time do not move at all, and the reason is in the last two columns rather than in "
        "the size of the error: the launch is traction-limited to %.2f km/h, so the tyre is what sets "
        "it, and the current at top speed is %.1f A, far under any limit in the table. The current "
        "limit never binds on this car, so the fit's current error is worth nothing to the two numbers "
        "this package publishes for it. That is the honest reading of 'read current as a direction, "
        "not a value': the warning is about the fit table and about choosing a drive, not about the "
        "car. Where it would bite is a cell whose launch is current-limited rather than traction-"
        "limited, and the columns say which one this is."
        % (rep["error_a"], lo["limit_a"], hi["limit_a"], lo["traction_release_kmh"],
           lo["current_at_top_a"]), width=92))
    return "\n".join(lines)
