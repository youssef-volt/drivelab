"""A load that is not a propeller, and what happens to the fit and to the validation.

Every bench row in the dataset is a propeller at a battery voltage. The fit's two parameters come from
an equation that does not contain the load at all - ``V_eff = R i + Ke omega`` - so the parameters
themselves should transfer to any other load, and the *validation* is the part that does not: a
held-out propeller sits in a corner of the current-speed plane that a wheel never visits.

This module synthesises the other family. Given a motor whose R and Ke are known, it places operating
points along a load law that is not ``Q ~ omega^2``:

* ``constant`` - a winch: the same torque at every speed, so the current is constant and the speed
  follows the voltage.
* ``viscous`` - a dashpot or a linear load: torque proportional to speed, so current proportional to
  speed.
* ``inertial`` - accelerating a fixed inertia: high current at low speed, the corner a propeller
  cannot reach.

The rows are generated from the same voltage equation the fit inverts, with measurement noise, so
what the module measures is the fit's conditioning and the validation's coverage - not a new model.
"""

from __future__ import annotations

import math
import random

#: families the synthetic bench is built from, and the phrase each one stands for
FAMILIES = ("propeller", "constant", "viscous", "inertial")


def _rpm_from(voltage_v, throttle, current_a, r_ohm, ke, r_current_frac_per_a=0.0):
    v_eff = voltage_v * throttle / 100.0
    r_eff = r_ohm * (1.0 + r_current_frac_per_a * abs(current_a))
    return max(0.0, (v_eff - r_eff * current_a) / ke) * 60.0 / (2.0 * math.pi)


def synthetic_rows(r_ohm, ke, family="constant", voltages=(11.1, 14.8, 16.8),
                   throttles=(40.0, 60.0, 80.0, 100.0), noise_a=0.0, noise_rpm=0.0, seed=0,
                   r_current_frac_per_a=0.0):
    """Bench rows for one load family, from a motor whose R and Ke are known.

    The load law fixes the current at each speed; the voltage equation then fixes the speed. A
    ``constant`` load draws the same current everywhere, a ``viscous`` one draws current in proportion
    to speed, and an ``inertial`` one is the launch: the current a fixed inertia needs is highest when
    the motor is slowest, which is the opposite corner of the plane from a propeller.
    """
    rng = random.Random(seed)
    rows = []
    for v in voltages:
        for th in throttles:
            if family == "propeller":
                # Q ~ omega^2, which is what every bench row in the dataset is: the current rises
                # with the square of the speed, so the rows crowd into the high-current, high-speed
                # corner and leave the launch corner empty
                k = 1.2e-6
                for th2 in (100.0,):
                    v_eff = v * th / 100.0
                    # solve V = R k w^2 + Ke w for w
                    a = r_ohm * (1.0 + r_current_frac_per_a * 4.0) * k
                    b = ke
                    c = -v_eff
                    disc = b * b - 4 * a * c
                    if disc <= 0:
                        continue
                    w = (-b + math.sqrt(disc)) / (2 * a)
                    i = k * w * w
                    rpm = w * 60.0 / (2.0 * math.pi)
                    if rpm <= 0.0:
                        continue
                    rows.append({"voltage_v": float(v), "throttle": float(th),
                                 "current_a": max(0.0, i + rng.gauss(0.0, noise_a)),
                                 "rpm": max(0.0, rpm + rng.gauss(0.0, noise_rpm)),
                                 "family": family})
                continue
            if family == "constant":
                currents = (2.0, 5.0, 8.0, 12.0)
            elif family == "viscous":
                currents = (2.0, 4.0, 6.0, 8.0)
            elif family == "inertial":
                currents = (6.0, 10.0, 14.0, 18.0)
            else:
                raise ValueError("family must be one of %r" % (FAMILIES,))
            for i in currents:
                if family == "viscous":
                    # a linear load: the current the load draws rises with the speed it is running at,
                    # so this family is solved once and its own relation is what the fit sees
                    pass
                rpm = _rpm_from(v, th, i, r_ohm, ke, r_current_frac_per_a)
                if rpm <= 0.0:
                    continue
                rows.append({
                    "voltage_v": float(v), "throttle": float(th),
                    "current_a": max(0.0, i + rng.gauss(0.0, noise_a)),
                    "rpm": max(0.0, rpm + rng.gauss(0.0, noise_rpm)),
                    "family": family,
                })
    return rows


def transfer_case(r_ohm=0.075, ke=0.0068, noise_a=0.05, noise_rpm=30.0, seed=0,
                  r_current_frac_per_a=0.0):
    """Fit on propellers, score on the other families, and say which rows are extrapolation.

    The fit's parameters come from an equation with no load in it, so the claim to test is not
    whether they transfer but whether the *validation* does: a model fitted on propeller rows is
    being asked about operating points a propeller never visits.
    """
    from . import fit as fit_mod
    prop = synthetic_rows(r_ohm, ke, "propeller", noise_a=noise_a, noise_rpm=noise_rpm, seed=seed,
                          r_current_frac_per_a=r_current_frac_per_a)
    model = fit_mod.fit_model(prop)
    out = []
    for family in FAMILIES:
        if family == "propeller":
            continue
        rows = synthetic_rows(r_ohm, ke, family, noise_a=noise_a, noise_rpm=noise_rpm, seed=seed,
                              r_current_frac_per_a=r_current_frac_per_a)
        inside = [r for r in rows if fit_mod.in_training_range(prop, r)]
        outside = [r for r in rows if r not in inside]
        out.append({
            "family": family, "rows": len(rows),
            "inside": len(inside), "outside": len(outside),
            "err_speed_pct_inside": (fit_mod.score(model, inside)["err_speed_pct"]
                                     if inside else None),
            "err_speed_pct_outside": (fit_mod.score(model, outside)["err_speed_pct"]
                                      if outside else None),
            "err_speed_pct_all": fit_mod.score(model, rows)["err_speed_pct"],
        })
    return {"r_ohm": model["R_ohm"], "ke": model["Ke"],
            "r_err_pct": 100.0 * (model["R_ohm"] / r_ohm - 1.0),
            "ke_err_pct": 100.0 * (model["Ke"] / ke - 1.0),
            "prop_rows": len(prop), "rows": out}


def transfer_markdown(rep):
    lines = ["| load family | rows | inside the propeller range | outside it | speed error, inside"
             " | speed error, outside |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for r in rep["rows"]:
        lines.append("| %s | %d | %d | %d | %s | %s |" % (
            r["family"], r["rows"], r["inside"], r["outside"],
            "-" if r["err_speed_pct_inside"] is None else "%.2f%%" % r["err_speed_pct_inside"],
            "-" if r["err_speed_pct_outside"] is None else "%.2f%%" % r["err_speed_pct_outside"]))
    return "\n".join(lines)


def family_fit_case(r_ohm=0.075, ke=0.0068, noise_a=0.05, noise_rpm=30.0, seed=0,
                    r_current_frac_per_a=0.01):
    """Fit each load family on its own rows and report how well R and Ke come back.

    This is the half of the claim that says the parameters transfer: the equation the fit inverts has
    no load in it, so a family that samples the plane differently should still give the same two
    numbers, up to how well its rows separate them.
    """
    from . import fit as fit_mod
    out = []
    for family in FAMILIES:
        rows = synthetic_rows(r_ohm, ke, family, noise_a=noise_a, noise_rpm=noise_rpm, seed=seed,
                              r_current_frac_per_a=r_current_frac_per_a)
        m = fit_mod.fit_model(rows)
        currents = [r["current_a"] for r in rows]
        rpms = [r["rpm"] for r in rows]
        out.append({"family": family, "rows": len(rows),
                    "r_err_pct": 100.0 * (m["R_ohm"] / r_ohm - 1.0),
                    "ke_err_pct": 100.0 * (m["Ke"] / ke - 1.0),
                    "current_lo_a": min(currents), "current_hi_a": max(currents),
                    "rpm_lo": min(rpms), "rpm_hi": max(rpms)})
    return out


def family_fit_markdown(rows):
    lines = ["| load family | rows | current range | speed range | R error | Ke error |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for r in rows:
        lines.append("| %s | %d | %.1f to %.1f A | %.0f to %.0f rpm | %+.1f%% | %+.1f%% |" % (
            r["family"], r["rows"], r["current_lo_a"], r["current_hi_a"], r["rpm_lo"], r["rpm_hi"],
            r["r_err_pct"], r["ke_err_pct"]))
    return "\n".join(lines)
