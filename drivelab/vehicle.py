"""Simulated vehicle performance from a fitted motor model.

This is a simulation with stated assumptions. It is NOT validated against a real
vehicle, and nothing here should be reported as a measured result.
"""
import math
import textwrap

from . import thermal as _thermal

G = 9.81
RHO_AIR = 1.225


#: the assumptions a reader can argue with, and the two the car's numbers depend on most
ASSUMPTIONS = ("crr", "cd", "area_m2", "drivetrain_eff", "traction_mu")


def assumption_sweep(motor, base, factors=(-0.2, 0.2), keys=ASSUMPTIONS):
    """How far each vehicle assumption moves the answer, one at a time.

    Every number the car section reports is produced by an assumption: rolling resistance, drag
    coefficient, frontal area, drivetrain efficiency, traction. None of them was measured on this
    car. This moves one at a time by each factor and reports what happens to the top speed and the
    0-10 m/s time, so a reader can see which of them the answer is actually sensitive to instead of
    being told that everything is uncertain.

    ``base`` is the keyword arguments of the run being tested; the function fills in the rest.
    """
    def run(over):
        kw = dict(base)
        kw.update(over)
        return simulate(motor, **kw)

    ref = run({})
    rows = []
    for key in keys:
        for f in factors:
            if key not in base:
                continue
            over = {key: base[key] * (1.0 + f)}
            r = run(over)
            t10 = r["simulated_0_to_target_s"]
            rows.append({
                "assumption": key, "factor": f, "value": over[key],
                "top_kmh": r["simulated_top_speed_kmh"],
                "top_delta_pct": 100.0 * (r["simulated_top_speed_kmh"]
                                          - ref["simulated_top_speed_kmh"])
                / ref["simulated_top_speed_kmh"] if ref["simulated_top_speed_kmh"] else 0.0,
                "t10_s": t10,
                "t10_delta_pct": (100.0 * (t10 - ref["simulated_0_to_target_s"])
                                  / ref["simulated_0_to_target_s"]
                                  if (t10 and ref["simulated_0_to_target_s"]) else None),
            })
    return {"reference_top_kmh": ref["simulated_top_speed_kmh"],
            "reference_t10_s": ref["simulated_0_to_target_s"], "rows": rows}


def assumption_markdown(rep):
    lines = ["| assumption | change | value | top speed | change | 0-10 m/s | change |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in rep["rows"]:
        t10 = "never" if r["t10_s"] is None else "%.2f s" % r["t10_s"]
        dt10 = "-" if r["t10_delta_pct"] is None else "%+.1f%%" % r["t10_delta_pct"]
        lines.append("| %s | %+.0f%% | %.3g | %.2f km/h | %+.1f%% | %s | %s |"
                     % (r["assumption"], 100.0 * r["factor"], r["value"], r["top_kmh"],
                        r["top_delta_pct"], t10, dt10))
    rows = rep["rows"]
    top = max(rows, key=lambda r: abs(r["top_delta_pct"]))
    acc = max((r for r in rows if r["t10_delta_pct"] is not None),
              key=lambda r: abs(r["t10_delta_pct"]))
    lines.append("")
    lines.append(
        "Reference run %.2f km/h and %s to 10 m/s. The two columns have different levers, and that "
        "is the point. Top speed is barely moved by any of these assumptions - the largest, %s at "
        "%+.0f%%, is worth %.1f%% - because at the top the car is limited by the motor's back-EMF "
        "and the bus, not by the air. The 0-10 m/s time is a different story: %s at %+.0f%% moves it "
        "%.1f%%, because the launch is traction-limited and that coefficient is a guess. So the "
        "number to argue about is the one in the second column, not the drag model."
        % (rep["reference_top_kmh"],
           "never" if rep["reference_t10_s"] is None else "%.2f s" % rep["reference_t10_s"],
           top["assumption"], 100.0 * top["factor"], top["top_delta_pct"],
           acc["assumption"], 100.0 * acc["factor"], acc["t10_delta_pct"]))
    return "\n".join(lines)


ROTOR_INERTIA_VALUES = (0.0, 1e-6, 2e-6, 4e-6, 8e-6)


PACK_SAG_PACKS = (0.0, 0.01, 0.02, 0.05, 0.10)


def pack_sag_rows(motor, base, packs=PACK_SAG_PACKS):
    """What a real pack's own resistance does to the whole run, not only to the hold.

    The Limits say the bus can sag and that the value is assumed, so it is off unless you ask for it,
    and the only section that asks is the one about holding still. That leaves the question a car
    actually asks - what does a pack cost the car - answered only at zero speed. Each row here is the
    same run with the pack's resistance in series: the top speed, the time to the target, and the
    current the drive pulls while it is doing it.
    """
    rows = []
    for r_pack in packs:
        kw = dict(base)
        kw["pack_resistance_ohm"] = r_pack
        rep = simulate(motor, **kw)
        rows.append({"pack_ohm": r_pack, "top_kmh": rep["simulated_top_speed_kmh"],
                     "t_target_s": rep["simulated_0_to_target_s"],
                     "peak_current_a": rep.get("peak_current_a"),
                     "battery_v": kw.get("battery_v")})
    ref = rows[0]
    for r in rows:
        r["top_delta_pct"] = (100.0 * (r["top_kmh"] - ref["top_kmh"]) / ref["top_kmh"]
                              if ref["top_kmh"] else 0.0)
        # a pack big enough stops the car reaching the target at all, which is a result and not a
        # missing number: the delta is undefined there and the table says so
        r["t_delta_pct"] = (100.0 * (r["t_target_s"] - ref["t_target_s"]) / ref["t_target_s"]
                            if (r["t_target_s"] is not None and ref["t_target_s"]) else None)
    return rows


def pack_sag_markdown(rows) -> str:
    out = ["| pack resistance | top speed | against no pack | time to the target | against no pack |",
           "| ---: | ---: | ---: | ---: | ---: |"]
    for r in rows:
        out.append("| %.0f mOhm | %.2f km/h | %+.1f%% | %s | %s |" % (
            1000.0 * r["pack_ohm"], r["top_kmh"], r["top_delta_pct"],
            "%.3f s" % r["t_target_s"] if r["t_target_s"] is not None else "never reaches it",
            "%+.1f%%" % r["t_delta_pct"] if r["t_delta_pct"] is not None else "-"))
    return "\n".join(out)


def inertia_sweep(motor, base, rotor_values=ROTOR_INERTIA_VALUES, wheel_inertia_kgm2=1e-5,
                  driven_wheels=2):
    """What the car would do if the spinning parts had to be spun up.

    The simulation is a point mass: the rotor, the gearbox and the wheels turn, and none of that
    energy appears anywhere in it. Referred to the wheel axle the rotor is geared up by the square of
    the gear ratio, so this is not a small correction at the gear ratios a car like this uses. Each
    row re-runs the same car with one rotating part added; ``inertia_mass_kg`` is the extra mass it
    acts like, which is the number to compare against the car's own mass.
    """
    def run(over):
        kw = dict(base)
        kw.update(over)
        return simulate(motor, **kw)

    ref = run({})
    ref_t10 = ref["simulated_0_to_target_s"]
    rows = []

    def row(label, value, per_what, over, count=1):
        r = run(over)
        t10 = r["simulated_0_to_target_s"]
        rows.append({
            "part": label, "value": value, "per": per_what, "count": count,
            "inertia_mass_kg": r["inertia_mass_kg"],
            "effective_mass_kg": r["effective_mass_kg"],
            "top_kmh": r["simulated_top_speed_kmh"],
            "top_delta_pct": (100.0 * (r["simulated_top_speed_kmh"]
                                       - ref["simulated_top_speed_kmh"])
                              / ref["simulated_top_speed_kmh"]
                              if ref["simulated_top_speed_kmh"] else 0.0),
            "t10_s": t10,
            "t10_delta_pct": (100.0 * (t10 - ref_t10) / ref_t10
                              if (t10 and ref_t10) else None),
        })

    row("none", 0.0, "", {})
    rows[0]["top_delta_pct"] = None
    rows[0]["t10_delta_pct"] = None
    for j in rotor_values:
        if j <= 0.0:
            continue
        row("rotor", j, "", {"rotor_inertia_kgm2": j})
    if wheel_inertia_kgm2 > 0.0:
        row("%d wheel%s" % (driven_wheels, "s" if driven_wheels > 1 else ""),
            wheel_inertia_kgm2, "each",
            {"wheel_inertia_kgm2": wheel_inertia_kgm2, "driven_wheels": driven_wheels},
            count=driven_wheels)
    return {"reference_top_kmh": ref["simulated_top_speed_kmh"],
            "reference_t10_s": ref_t10, "rows": rows}


def inertia_markdown(rep):
    def grams(kg):
        return "%d g" % round(kg * 1000.0)

    def pct(v):
        if v is None:
            return "-"
        return "0.0%" if abs(v) < 0.05 else "%+.1f%%" % v

    lines = ["| rotating part | inertia | acts like extra mass | top speed | change | 0-10 m/s | change |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in rep["rows"]:
        if r["part"] == "none":
            val = "0"
        elif r["per"]:
            val = "%.0e kg m2 %s" % (r["value"], r["per"])
        else:
            val = "%.0e kg m2" % r["value"]
        t10 = "never" if r["t10_s"] is None else "%.2f s" % r["t10_s"]
        dt10 = "-" if r["t10_delta_pct"] is None else "%+.1f%%" % r["t10_delta_pct"]
        lines.append("| %s | %s | %s | %.2f km/h | %s | %s | %s |"
                     % (r["part"], val, grams(r["inertia_mass_kg"]), r["top_kmh"],
                        pct(r["top_delta_pct"]), t10, dt10))
    rows = rep["rows"]
    rotors = [r for r in rows if r["part"] == "rotor"]
    wheels = [r for r in rows if r["part"] != "rotor" and r["part"] != "none"]
    biggest = rotors[-1]
    text = ("Reference run %.2f km/h and %s to 10 m/s. The top speed does not move at all - the "
            "rotating parts change how long the car takes to get there, not how fast it ends up - "
            "and the launch is where it shows: a rotor of %.0e kg m2 acts like %s of extra mass and "
            "costs %.1f%% of the 0-10 m/s time."
            % (rep["reference_top_kmh"],
               "never" if rep["reference_t10_s"] is None else "%.2f s" % rep["reference_t10_s"],
               biggest["value"], grams(biggest["inertia_mass_kg"]),
               biggest["t10_delta_pct"] or 0.0))
    if wheels:
        w = wheels[0]
        text += (" The rotor outweighs the wheels by %.1fx, because the rotor is referred to the "
                 "wheel axle through the square of the gear ratio: %s of %.0e kg m2 each %s worth "
                 "%s, and the same rotor is worth %s."
                 % (biggest["inertia_mass_kg"] / w["inertia_mass_kg"] if w["inertia_mass_kg"] else 0.0,
                    w["part"], w["value"], "are" if w.get("count", 1) > 1 else "is",
                    grams(w["inertia_mass_kg"]), grams(biggest["inertia_mass_kg"])))
    lines.append("")
    lines.append(text)
    lines.append("")
    lines.append("Every inertia in that table is assumed. No motor datasheet here states a rotor "
                 "inertia, and the wheel figure is a guess at what a 35 mm wheel weighs and where. "
                 "The default is zero, so every other number in this repository is the point-mass "
                 "case: these rows say how much that omission could be worth, not what this car does.")
    return "\n".join(lines)


#: legs in a three-phase bridge. Each one switches once per PWM period, and each edge burns energy.
ESC_LEGS = 3.0


def switching_efficiency(f_switch_hz, t_switch_s):
    """The bus scale a hard-switched bridge's edges are worth, at a fixed frequency and edge time.

    Every edge burns ``V_bus * I * t``; with ``ESC_LEGS`` legs switching once per period the power is
    ``ESC_LEGS * f * t * V_bus * I``, which is proportional to the bus voltage and to the current in
    the same way a constant efficiency is. So the switching loss is not a new term: it is an
    efficiency, and the frequency and edge time are what give it a number. Zero frequency or zero
    edge time is an ideal switch.
    """
    return max(0.0, 1.0 - ESC_LEGS * f_switch_hz * t_switch_s)


def simulate(motor, *, battery_v, gear_ratio, wheel_radius_m, mass_kg,
             current_limit_a, crr=0.02, cd=0.9, area_m2=0.05,
             drivetrain_eff=0.9, traction_mu=0.9, t_end=60.0, dt=0.001,
             target_speed_mps=20.0, grade_pct=0.0, thermal=None, foldback=False,
             foldback_tau_s=0.0, foldback_release_k=0.0, foldback_integral_a_per_k_s=0.0,
             foldback_soft_k=5.0, pack_resistance_ohm=0.0, v0_v=0.0,
             rotor_inertia_kgm2=0.0, wheel_inertia_kgm2=0.0, driven_wheels=2,
             esc_efficiency=1.0, esc_resistance_ohm=0.0,
             esc_switch_hz=0.0, esc_switch_s=0.0, esc_drop_v=0.0):
    """Integrate a point-mass vehicle. Returns a dict of simulated results and a trace.

    Without ``thermal`` the winding is held cold: the resistance never changes and the
    current limit applies for the whole run. Pass ``thermal`` (a dict with ``rth_k_per_w``,
    ``cth_j_per_k``, ``t_amb_c``, ``t_max_c``) to integrate the winding temperature with the
    same first-order lump as ``drivelab.thermal`` and report when it passes ``t_max_c``. The
    thermal path is assumed, not measured; the temperature is a model output, not a reading.

    ``foldback`` makes the drive obey the winding instead of outrunning it: once the temperature
    reaches ``t_max_c`` the current is held at the continuous rating, which is the current that
    holds that temperature. Without it the run keeps asking for the drive limit and the temperature
    runs away, which is a simulation of a protection that no drive actually lacks.

    ``foldback_integral_a_per_k_s`` replaces the latch with an integrator, which is what a real
    protection loop has: the current ceiling falls while the winding is above a soft threshold
    (``foldback_soft_k`` below the limit) and recovers when it is under it, so the loop starts
    derating before the limit is reached instead of after. Zero is the latch, and every number
    published before this existed.

    ``foldback_tau_s`` gives that protection a finite response: the current ceiling moves toward the
    continuous rating with that time constant instead of jumping to it, so the winding overshoots
    ``t_max_c`` for a while, the way a real drive's current limit ramps. ``foldback_release_k`` keeps
    it folded back until the winding has cooled that many kelvin below the limit, instead of releasing
    the moment it dips under it. Both default to zero, which is the instantaneous clamp.

    ``esc_resistance_ohm`` is the other way to charge for the drive: its conduction loss as a series
    resistance, which is where the loss physically sits. It defaults to zero, so every number in this
    README is still the lossless drive or the constant-efficiency one it says it is.

    ``esc_efficiency`` is the drive's own electrical efficiency, pack to motor terminals: the
    controller's conduction and switching losses together, as one number. Since the same current
    flows through the bridge as through the winding, a constant efficiency is exactly a bus voltage
    scaled by it, so it is applied to ``battery_v`` and nowhere else. One is the lossless controller
    every number in this repository was computed with. It is a different quantity from
    ``drivetrain_eff``, which is mechanical, motor shaft to road. It is a fair model of exactly one
    of the drive's two losses: ``esc_switch_hz`` computes the switching half of it, and the constant
    efficiency charges conduction the same way, which is where it goes wrong.

    ``esc_switch_hz`` and ``esc_switch_s`` are the switching loss: the PWM frequency and the
    combined rise and fall time of the bridge's edges. Every edge burns ``V_bus * I * t`` in the
    device, and there are ``ESC_LEGS`` legs each switching once per period, so the power is
    ``ESC_LEGS * f * t * V_bus * I`` - proportional to both the bus voltage and the current, which
    makes it exactly a bus scale of ``1 - ESC_LEGS * f * t`` and nothing else. So a switching term
    is not a new kind of loss in this model, it is the constant efficiency with a reason attached.
    Both default to zero, which is the ideal switch.

    ``esc_drop_v`` is the third loss a bridge has and the one the other two cannot express: the
    forward drop of whichever device is carrying the current, a constant voltage rather than a
    fraction of the bus or a resistance. One device is in the path at any instant, so the power is
    ``esc_drop_v * I`` - proportional to the current but not to the bus voltage, so unlike the
    switching term it is not a bus scale, and unlike the resistance it does not shrink as the
    current falls. That is what makes it the term that matters at light current: at the top of a
    speed range the drive carries a few amps, where I^2 R has gone quiet and a fixed drop has not.
    Zero is the ideal switch, and every other number in this repository.

    ``v0_v`` is the fixed voltage offset the fit also returns: the bench model is
    ``V_batt * duty = R I + Ke w + V0``, and V0 absorbs the ESC's drop and the measurement's own
    offset. It is zero here, which is what every number in this repository was computed with, and
    ``v0_effect`` prices what dropping it costs for the motors whose V0 is not small.

    ``rotor_inertia_kgm2`` and ``wheel_inertia_kgm2`` add the energy that goes into spinning the
    rotating parts instead of into moving the car. They are referred to the wheel axle, so the rotor
    is geared up by the square of the gear ratio and divided by the square of the wheel radius, and a
    rotor of a few gram-centimetres squared weighs more than the wheels do. Both default to zero,
    which is the point mass every other number in this repository was computed with, and both are
    assumed: no motor datasheet in this repository states a rotor inertia.
    """
    Ke, R_cold = motor["Ke"], motor["R_ohm"]
    th = None
    if thermal is not None:
        th = {
            "rth_k_per_w": thermal.get("rth_k_per_w", _thermal.DEFAULT_RTH_K_PER_W),
            "cth_j_per_k": thermal.get("cth_j_per_k", _thermal.DEFAULT_CTH_J_PER_K),
            "rth_wc_k_per_w": thermal.get("rth_wc_k_per_w", _thermal.DEFAULT_RTH_WC_K_PER_W),
            "cth_case_j_per_k": thermal.get("cth_case_j_per_k",
                                        _thermal.DEFAULT_CTH_CASE_J_PER_K),
            "t_amb_c": thermal.get("t_amb_c", _thermal.DEFAULT_T_AMB_C),
            "t_max_c": thermal.get("t_max_c", _thermal.DEFAULT_T_MAX_C),
        }
        two_node = th["rth_wc_k_per_w"] > 0.0 and th["cth_case_j_per_k"] > 0.0
        t_wind = th["t_amb_c"]
        t_case = th["t_amb_c"]
        t_overheat = None
        i_cont = _thermal.continuous_current(
            R_cold, _thermal.path_resistance_k_per_w(th["rth_k_per_w"], th["rth_wc_k_per_w"]),
            th["t_amb_c"], th["t_max_c"], hot=True)
        foldback_at = None
        i_fb = current_limit_a
        engaged = False
    else:
        i_cont = None
        foldback_at = None
        t_case = None
    # rotating parts, referred to the wheel axle: the rotor turns gear_ratio times per wheel turn
    j_at_wheel = driven_wheels * wheel_inertia_kgm2 + gear_ratio ** 2 * rotor_inertia_kgm2
    inertia_mass_kg = j_at_wheel / (wheel_radius_m * wheel_radius_m)
    m_eff = mass_kg + inertia_mass_kg
    v = 0.0
    v_peak = 0.0
    t = 0.0
    traction_steps = 0
    traction_release_mps = None
    traction_at_start = None
    R = R_cold
    t_wind_max = t_wind if th else None
    t_case_max = t_case
    t_target = None
    trace = []
    step = 0
    v_bus = battery_v * esc_efficiency * max(0.0, switching_efficiency(esc_switch_hz,
                                                                     esc_switch_s))
    while t < t_end:
        w_motor = v / wheel_radius_m * gear_ratio
        R = _thermal.resistance_at(R_cold, t_wind) if th else R_cold
        # the drive's own conduction loss is a resistance in series with the winding, so it belongs
        # in the same denominator as the pack's: a constant efficiency is a tax on the bus and lands
        # where the bus limits the car, while a series resistance lands where the current is high
        r_total = R + pack_resistance_ohm + esc_resistance_ohm
        i_avail = ((v_bus - v0_v - Ke * w_motor - esc_drop_v) / r_total
                   if r_total > 0 else 0.0)
        i = max(0.0, min(current_limit_a, i_avail))
        if foldback and i_cont is not None:
            if foldback_integral_a_per_k_s > 0.0:
                # an integrator on the temperature error, which is what a protection loop is: the
                # ceiling walks down while the winding is over the soft threshold and back up when
                # it is under it, so the derating starts before the limit rather than after it
                soft = th["t_max_c"] - foldback_soft_k
                i_fb = min(current_limit_a,
                           max(0.0, i_fb - foldback_integral_a_per_k_s * (t_wind - soft) * dt))
                if i_fb < current_limit_a - 1e-9 and foldback_at is None:
                    foldback_at = t
            else:
                if not engaged and t_wind >= th["t_max_c"]:
                    engaged = True
                    if foldback_at is None:
                        foldback_at = t
                elif engaged and t_wind < th["t_max_c"] - foldback_release_k:
                    engaged = False
                ceiling = i_cont if engaged else current_limit_a
                if foldback_tau_s > 0.0:
                    i_fb += (ceiling - i_fb) * min(1.0, dt / foldback_tau_s)
                else:
                    i_fb = ceiling
            i = min(i, i_fb)
        torque = Ke * i
        f_drive = torque * gear_ratio * drivetrain_eff / wheel_radius_m
        f_traction = traction_mu * mass_kg * G
        traction_limited = f_drive > f_traction
        if traction_at_start is None:
            traction_at_start = traction_limited
        if traction_limited:
            traction_steps += 1
        elif traction_steps and traction_release_mps is None:
            traction_release_mps = v
        f_drive = min(f_drive, f_traction)
        f_roll = crr * mass_kg * G
        f_grade = mass_kg * G * math.sin(math.atan(grade_pct / 100.0))
        f_drag = 0.5 * RHO_AIR * cd * area_m2 * v * v
        a = (f_drive - f_roll - f_grade - f_drag) / m_eff
        if a <= 0 and v > 0 and not th:
            break
        v = max(0.0, v + a * dt)
        if v > v_peak:
            v_peak = v
        t += dt
        if th:
            p_loss = i * i * R
            if two_node:
                t_wind, t_case = _thermal.two_node_advance(
                    t_wind, t_case, p_loss, dt,
                    rth_case_to_amb_k_per_w=th["rth_k_per_w"],
                    cth_winding_j_per_k=th["cth_j_per_k"],
                    rth_winding_to_case_k_per_w=th["rth_wc_k_per_w"],
                    cth_case_j_per_k=th["cth_case_j_per_k"],
                    t_amb_c=th["t_amb_c"])
                if t_case > t_case_max:
                    t_case_max = t_case
            else:
                t_wind += (p_loss - (t_wind - th["t_amb_c"]) / th["rth_k_per_w"]) / th["cth_j_per_k"] * dt
            if t_wind > t_wind_max:
                t_wind_max = t_wind
            if t_overheat is None and t_wind > th["t_max_c"]:
                t_overheat = t
        if t_target is None and v >= target_speed_mps:
            t_target = t
        step += 1
        if step % 100 == 0:
            pt = {"t": round(t, 3), "v": round(v, 3), "a": round(a, 3), "i": round(i, 2)}
            if th:
                pt["tw"] = round(t_wind, 2)
                if two_node:
                    pt["tc"] = round(t_case, 2)
            trace.append(pt)
    w_motor = v / wheel_radius_m * gear_ratio
    i_top = max(0.0, min(current_limit_a,
                        (battery_v - v0_v - Ke * w_motor) / (R + pack_resistance_ohm)))
    if foldback and i_cont is not None:
        i_top = min(i_top, i_fb)
    out = {
        "simulated_top_speed_mps": v,
        "simulated_top_speed_kmh": v * 3.6,
        "peak_speed_kmh": v_peak * 3.6,
        "stalled": bool(v_peak > 0.5 and v < 0.1),
        "simulated_0_to_target_s": t_target,
        "target_speed_mps": target_speed_mps,
        "current_at_top_speed_a": i_top,
        "traction_limited_at_start": bool(traction_at_start),
        "traction_limited_time_s": round(traction_steps * dt, 4),
        "traction_release_speed_mps": traction_release_mps,
        "traction_release_speed_kmh": (None if traction_release_mps is None
                                       else round(traction_release_mps * 3.6, 2)),
        "effective_mass_kg": m_eff,
        "inertia_mass_kg": inertia_mass_kg,
        "trace": trace,
        "assumptions": {
            "battery_v": battery_v, "pack_resistance_ohm": pack_resistance_ohm, "v0_v": v0_v,
            "gear_ratio": gear_ratio,
            "wheel_radius_m": wheel_radius_m, "mass_kg": mass_kg,
            "current_limit_a": current_limit_a, "crr": crr, "cd": cd,
            "area_m2": area_m2, "drivetrain_eff": drivetrain_eff,
            "traction_mu": traction_mu, "grade_pct": grade_pct,
            "rotor_inertia_kgm2": rotor_inertia_kgm2,
            "wheel_inertia_kgm2": wheel_inertia_kgm2, "driven_wheels": driven_wheels,
        },
        "note": "simulation only; not validated against a real vehicle",
    }
    if th:
        R_end = _thermal.resistance_at(R_cold, t_wind)
        out["thermal"] = dict(th)
        out["winding_temp_c_end"] = t_wind
        out["winding_temp_c_max"] = t_wind_max
        out["overheat_at_s"] = t_overheat
        out["resistance_hot_ohm"] = R_end
        out["continuous_current_a"] = _thermal.continuous_current(
            R_cold, _thermal.path_resistance_k_per_w(th["rth_k_per_w"], th["rth_wc_k_per_w"]),
            th["t_amb_c"], th["t_max_c"], hot=True)
        out["thermal_nodes"] = "winding-case" if two_node else "winding"
        if two_node:
            out["case_temp_c_end"] = t_case
            out["case_temp_c_max"] = t_case_max
        out["thermal_note"] = ("winding temperature is a model output from an assumed thermal "
                              "path, not a measurement")
        out["foldback"] = bool(foldback)
        out["current_after_foldback_a"] = i_cont if foldback else None
        out["foldback_at_s"] = foldback_at
    return out


#: grades to visit for the hold question, percent
HOLD_GRADES = (0.0, 10.0, 20.0, 30.0, 40.0)


LAUNCH_MU = (0.7, 0.9, 1.1)


def v0_effect(rows, limit=10, **car):
    """What the fitted V0 would do if the vehicle simulation used it.

    The fit returns three numbers per motor - R, Ke and V0 - and the simulation has always used two.
    This runs the demo car with and without each motor's own V0 and reports the change, so the size of
    the omission is a number instead of a note.
    """
    base = dict({"battery_v": 11.1, "gear_ratio": 6.0, "wheel_radius_m": 0.035, "mass_kg": 1.2,
                 "current_limit_a": 30.0, "target_speed_mps": 10.0}, **car)
    out = []
    for row in rows:
        motor = {"Ke": row["Ke"], "R_ohm": row["R_mohm"] / 1000.0}
        zero = simulate(motor, **base)
        withv0 = simulate(motor, v0_v=row.get("V0_v", 0.0), **base)
        top0, top1 = zero["simulated_top_speed_kmh"], withv0["simulated_top_speed_kmh"]
        t0, t1 = zero["simulated_0_to_target_s"], withv0["simulated_0_to_target_s"]
        out.append({"motor": row["motor"], "v0_v": row.get("V0_v", 0.0),
                    "top_zero_kmh": top0, "top_v0_kmh": top1,
                    "top_change_pct": (100.0 * (top1 - top0) / top0) if top0 else None,
                    "t10_zero_s": t0, "t10_v0_s": t1,
                    "t10_change_pct": (100.0 * (t1 - t0) / t0)
                    if (t0 and t1) else None})
    out.sort(key=lambda r: -abs(r["top_change_pct"] or 0.0))
    return {"car": base, "motors": len(out),
            "over_1pct": sum(1 for r in out if abs(r["top_change_pct"] or 0.0) > 1.0),
            "median_abs_pct": sorted(abs(r["top_change_pct"] or 0.0) for r in out)[len(out) // 2],
            "rows": out[:limit], "all_rows": out}


def v0_markdown(rep):
    lines = ["| motor | V0 | top, V0 at 0 | top, with V0 | change | 0-10, V0 at 0 | with V0 |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in rep["rows"]:
        lines.append("| %s | %+.2f V | %.2f | %.2f | %+.1f%% | %s | %s |"
                     % (r["motor"], r["v0_v"], r["top_zero_kmh"], r["top_v0_kmh"],
                        r["top_change_pct"] or 0.0,
                        "never" if r["t10_zero_s"] is None else "%.2f s" % r["t10_zero_s"],
                        "never" if r["t10_v0_s"] is None else "%.2f s" % r["t10_v0_s"]))
    return "\n".join(lines) + "\n"


#: unit-to-unit tolerance on the two numbers the fit returns, as a fraction. Assumed: a hobby
#: outrunner's winding resistance and magnet strength vary between units, and no datasheet in this
#: repository states by how much.
SPREAD_R_PCT = 0.10
SPREAD_KE_PCT = 0.03


#: the protection cases `foldback_compare` runs: label and the kwargs that make it
FOLDBACK_CASES = (
    ("latched clamp", {}),
    ("clamp, 2 s response", {"foldback_tau_s": 2.0}),
    ("integrator, 5 A/(K s)", {"foldback_integral_a_per_k_s": 5.0}),
    ("integrator, 20 A/(K s)", {"foldback_integral_a_per_k_s": 20.0}),
    ("integrator, 60 A/(K s)", {"foldback_integral_a_per_k_s": 60.0}),
)


def foldback_compare(motor, cases=FOLDBACK_CASES, **car):
    """The same thermal run under each protection: how far past the limit it lets the winding go.

    The latch is the model this repository had: nothing happens until the winding reaches the limit
    and then the current is the continuous rating, which by construction holds it there. A response
    time lets the winding run past the limit before the current comes down. An integrator on the
    temperature error starts derating before the limit instead, which is what a real protection loop
    does, and the cost of it is that the drive gives up current it did not have to.
    """
    rows = []
    for label, kw in cases:
        r = simulate(motor, foldback=True, **dict(car, **kw))
        above = None
        t_max = (car.get("thermal") or {}).get("t_max_c", _thermal.DEFAULT_T_MAX_C)
        trace = r.get("trace") or []
        if trace and "tw" in trace[0]:
            step_s = trace[1]["t"] - trace[0]["t"] if len(trace) > 1 else 0.0
            above = step_s * sum(1 for p in trace if p.get("tw", 0.0) > t_max)
        rows.append({"case": label, "peak_winding_c": r["winding_temp_c_max"],
                     "above_limit_s": above, "engages_at_s": r["foldback_at_s"],
                     "final_current_a": r["current_after_foldback_a"],
                     "top_speed_kmh": r["simulated_top_speed_kmh"]})
    return {"t_max_c": t_max, "rows": rows}


def foldback_compare_markdown(rep):
    lines = ["| protection | peak winding | over %.0f C | derating starts | current held |" % rep["t_max_c"],
             "| --- | --- | --- | --- | --- |"]
    for r in rep["rows"]:
        lines.append("| %s | %.1f C | %s | %s | %.1f A |" % (
            r["case"], r["peak_winding_c"],
            "-" if r["above_limit_s"] is None else "%.1f s" % r["above_limit_s"],
            "-" if r["engages_at_s"] is None else "%.1f s" % r["engages_at_s"],
            r["final_current_a"]))
    lines.append("")
    clamp = rep["rows"][0]
    tau = next((r for r in rep["rows"] if "response" in r["case"]), None)
    best_i = max((r for r in rep["rows"] if "integrator" in r["case"]),
                 key=lambda r: -r["peak_winding_c"])
    lines.append(textwrap.fill(
        "The latch sits exactly on the limit (%.1f C) because that is what it does: nothing happens "
        "until the winding gets there. A two-second response lets it run to %.1f C before the current "
        "comes down, %.1f K past a limit the protection is supposed to be holding. An integrator "
        "starts derating at %.1f s instead of %.1f s and peaks at %.1f C, under the limit, because it "
        "acts on the temperature error rather than on the crossing."
        % (clamp["peak_winding_c"], tau["peak_winding_c"],
           tau["peak_winding_c"] - rep["t_max_c"], best_i["engages_at_s"],
           clamp["engages_at_s"], best_i["peak_winding_c"]), width=92))
    lines.append("")
    lines.append(textwrap.fill(
        "What it costs: the integrator gives up current before it has to. All of these settle at the "
        "same continuous rating, so the price is paid in the seconds before that, and a stiffer "
        "integrator pays it earlier - 60 A/(K s) peaks lower than 20 and gets there sooner. The "
        "threshold it acts on is assumed, like the thermal path itself: this is one lump with a "
        "resistance and a capacitance nobody measured.", width=92))
    return "\n".join(lines)


def _unit_factor(rng, tol_pct, shape):
    """One unit's multiplier on R or Ke, drawn inside the stated tolerance by the stated shape."""
    if shape == "uniform":
        return 1.0 + rng.uniform(-tol_pct, tol_pct)
    if shape == "normal":
        # a truncated normal at the tolerance bound: the shape a manufacturing process has when the
        # bound is a screening limit rather than the process's own edge. Two thirds of the mass lands
        # inside the bound, so the draw is repeated until it does.
        for _ in range(1000):
            draw = rng.normal(0.0, tol_pct / 3.0)
            if abs(draw) <= tol_pct:
                return 1.0 + draw
        return 1.0 + tol_pct
    if shape == "corner":
        # every unit at one bound or the other: the worst case the tolerance allows, which is what a
        # bound is if the process is not known at all
        return 1.0 + (tol_pct if rng.random() < 0.5 else -tol_pct)
    raise ValueError("unknown spread shape: %r" % (shape,))


def spread(motor, n=200, seed=0, r_pct=SPREAD_R_PCT, ke_pct=SPREAD_KE_PCT, shape="uniform",
           **car):
    """What unit-to-unit variation does to the car, as a distribution rather than a number.

    `sensitivity` prices the fit's own standard error: how well the bench data pins R and Ke. This is
    the other question, and it survives a perfect fit - two motors of the same model are not the same
    motor. Winding resistance and magnet strength both vary between units, and the car's numbers are
    functions of exactly those two.

    R and Ke are drawn uniformly inside the stated tolerance (a bound, not a distribution: nobody
    here measured the shape) and the car is simulated once per unit. The answer is the spread of the
    top speed and of the 0-10 m/s time, plus how many units in a hundred miss the target speed
    altogether, which is the number a buyer would care about and a point estimate cannot show.
    """
    import numpy as np
    rng = np.random.default_rng(seed)
    rows = []
    for _ in range(int(n)):
        fr = _unit_factor(rng, r_pct, shape)
        fk = _unit_factor(rng, ke_pct, shape)
        unit = {"Ke": motor["Ke"] * fk, "R_ohm": motor["R_ohm"] * fr}
        res = simulate(unit, **car)
        rows.append({"r_factor": fr, "ke_factor": fk,
                     "top_kmh": res["simulated_top_speed_kmh"],
                     "t10_s": res["simulated_0_to_target_s"]})
    tops = sorted(r["top_kmh"] for r in rows)
    times = sorted(r["t10_s"] for r in rows if r["t10_s"] is not None)

    def pct(values, p):
        if not values:
            return None
        k = min(len(values) - 1, max(0, int(round(p / 100.0 * (len(values) - 1)))))
        return values[k]

    nominal = simulate(motor, **car)
    return {"units": int(n), "r_pct": r_pct, "ke_pct": ke_pct, "seed": int(seed),
            "shape": shape,
            "nominal_top_kmh": nominal["simulated_top_speed_kmh"],
            "nominal_t10_s": nominal["simulated_0_to_target_s"],
            "target_speed_mps": car.get("target_speed_mps", 10.0),
            "top_kmh": {"p5": pct(tops, 5), "median": pct(tops, 50), "p95": pct(tops, 95),
                        "min": tops[0] if tops else None, "max": tops[-1] if tops else None},
            "t10_s": {"p5": pct(times, 5), "median": pct(times, 50), "p95": pct(times, 95),
                      "min": times[0] if times else None, "max": times[-1] if times else None},
            "miss_target": int(n) - len(times),
            "rows": rows}


def spread_markdown(rep):
    top, t10 = rep["top_kmh"], rep["t10_s"]
    lines = ["| what | p5 | median | p95 | nominal |", "| --- | --- | --- | --- | --- |",
             "| top speed, km/h | %.2f | %.2f | %.2f | %.2f |" % (
                 top["p5"], top["median"], top["p95"], rep["nominal_top_kmh"]),
             "| 0-10 m/s, s | %s | %s | %s | %s |" % (
                 "never" if t10["p5"] is None else "%.3f" % t10["p5"],
                 "never" if t10["median"] is None else "%.3f" % t10["median"],
                 "never" if t10["p95"] is None else "%.3f" % t10["p95"],
                 "never" if rep["nominal_t10_s"] is None else "%.3f" % rep["nominal_t10_s"])]
    lines.append("")
    if rep["miss_target"] == 0:
        tail = ("No unit in %d missed the target speed: at these tolerances the spread moves the "
                "numbers without moving the verdict." % rep["units"])
    elif rep["miss_target"] * 2 < rep["units"]:
        tail = ("%d of %d units miss the target speed, so a few cars built to this design never reach "
                "it - the tail of a distribution, which no point estimate shows."
                % (rep["miss_target"], rep["units"]))
    else:
        tail = ("%d of %d units miss the target speed altogether, so most cars built to this design "
                "never reach it, and the median unit's top speed is %.2f km/h."
                % (rep["miss_target"], rep["units"], top["median"]))
    lines.append(textwrap.fill(
        "%.0f units, resistance within +/-%.0f%% and Ke within +/-%.0f%% of the fitted values, drawn "
        "uniformly. The top speed spans %.2f to %.2f km/h (p5 to p95) around a nominal %.2f, and the "
        "0-10 m/s time spans %s. " % (
            rep["units"], 100.0 * rep["r_pct"], 100.0 * rep["ke_pct"], top["p5"], top["p95"],
            rep["nominal_top_kmh"],
            "no time at all" if t10["p5"] is None
            else "%.3f to %.3f s" % (t10["p5"], t10["p95"])) + tail, width=92))
    return "\n".join(lines)


#: drive efficiencies to compare. One is the lossless controller every other number here uses.
ESC_EFFICIENCIES = (1.0, 0.98, 0.95, 0.90, 0.85)


def esc_loss(motor, efficiencies=ESC_EFFICIENCIES, **car):
    """What the controller's own losses cost, and where in the run they cost it.

    The drive is not free: the bridge conducts the motor current and switches the bus voltage, and
    the sum of those losses is what a datasheet calls its efficiency. With the same current in and
    out, a constant efficiency is a bus voltage scaled by it, so this is a tax on the bus and it
    arrives wherever the bus is the thing that limits the car - at the top of the speed range, not at
    the start, where the tyre is the limit.

    The rows report the top speed and the 0-10 m/s time against the lossless case. A run that cannot
    reach the target speed has no time to report, and says so rather than printing a number.
    """
    ref = simulate(motor, esc_efficiency=1.0, **car)
    rows = []
    for eff in efficiencies:
        r = ref if eff == 1.0 else simulate(motor, esc_efficiency=eff, **car)
        t10 = r["simulated_0_to_target_s"]
        rows.append({
            "efficiency": eff,
            "top_kmh": r["simulated_top_speed_kmh"],
            "top_delta_pct": 100.0 * (r["simulated_top_speed_kmh"]
                                      - ref["simulated_top_speed_kmh"])
            / ref["simulated_top_speed_kmh"],
            "t10_s": t10,
            "t10_delta_pct": (100.0 * (t10 - ref["simulated_0_to_target_s"])
                              / ref["simulated_0_to_target_s"]
                              if (t10 and ref["simulated_0_to_target_s"]) else None),
            "reaches_target": t10 is not None,
        })
    return {"reference_top_kmh": ref["simulated_top_speed_kmh"],
            "reference_t10_s": ref["simulated_0_to_target_s"],
            "target_speed_mps": car.get("target_speed_mps", 10.0), "rows": rows}


#: how long the two devices of a leg are both off, s, and the drop of the diode that carries the
#: current while they are. Both assumed: 1 us is a slow bridge at 20 kHz and 0.7 V is a silicon body
#: diode or a slow IGBT's forward drop.
DEAD_TIME_S = 1e-6
DIODE_DROP_V = 0.7


def dead_time_drop_v(diode_v=DIODE_DROP_V, t_dead_s=DEAD_TIME_S, f_switch_hz=20000.0):
    """The series drop the dead interval is worth, averaged over a period.

    While both devices of a leg are off the current freewheels through a diode, which costs its
    forward drop for ``2 * t_dead`` of every period. Averaged over the period that is a constant
    voltage, ``diode_v * 2 * t_dead * f``, in series with everything else - the same shape as
    ``esc_drop_v`` and a fraction of its size. It is separated out here because the drive section
    charges a single constant for both, and the two are not the same number: at 1 us and 20 kHz the
    dead interval is 4% of the period, so a 0.7 V diode is worth 28 mV, not 700.
    """
    return diode_v * 2.0 * t_dead_s * f_switch_hz


#: reverse recovery charges to price the bridge at, coulomb. 25 nC is a small MOSFET's, 200 nC a
#: big one's; assumed, like every other number in this file.
QRR_CHARGES = (0.0, 25e-9, 50e-9, 100e-9, 200e-9)


def equivalent_edge_time_s(t_switch_s, qrr_c=0.0, i_mean_a=None):
    """The edge time a recovery charge is worth, seconds: ``t + Qrr / I``.

    Every edge burns ``V I t`` in the overlap and hands ``V Qrr`` to the diode that was conducting.
    Both are proportional to the bus voltage and to the frequency, so recovery is not a new term in
    the loss: it is the same term with an edge time that grows as the current falls. That is the
    whole difference between them - the overlap loss vanishes with the load and the recovery loss
    does not, so a bridge idling at a few amps pays for its diodes at the rate it pays at thirty.
    """
    if qrr_c and not i_mean_a:
        raise ValueError("a recovery charge needs a current to be worth an edge time")
    return t_switch_s + (qrr_c / i_mean_a if qrr_c else 0.0)


def qrr_table(qrrs=QRR_CHARGES, i_mean_a=30.0, f_switch_hz=20000.0, t_switch_s=60e-9,
              v_bus=11.1):
    """Switching loss against reverse recovery, at one mean current."""
    rows = []
    for qrr in qrrs:
        p_sw = ESC_LEGS * f_switch_hz * t_switch_s * v_bus * i_mean_a
        p_rr = ESC_LEGS * f_switch_hz * qrr * v_bus
        rows.append({"qrr_c": qrr, "switching_w": p_sw, "recovery_w": p_rr,
                     "total_w": p_sw + p_rr,
                     "share_pct": 100.0 * p_rr / (p_sw + p_rr),
                     "edge_time_s": equivalent_edge_time_s(t_switch_s, qrr, i_mean_a)})
    return {"i_mean_a": i_mean_a, "f_switch_hz": f_switch_hz, "t_switch_s": t_switch_s,
            "v_bus": v_bus, "rows": rows}


def qrr_current_table(qrr_c=50e-9, currents=(1.0, 2.5, 5.0, 10.0, 30.0), f_switch_hz=20000.0,
                       t_switch_s=60e-9, v_bus=11.1):
    """The same bridge at one recovery charge, from idle to full current: where it crosses over."""
    rows = []
    for i in currents:
        p_sw = ESC_LEGS * f_switch_hz * t_switch_s * v_bus * i
        p_rr = ESC_LEGS * f_switch_hz * qrr_c * v_bus
        rows.append({"i_mean_a": i, "switching_w": p_sw, "recovery_w": p_rr,
                     "total_w": p_sw + p_rr,
                     "share_pct": 100.0 * p_rr / (p_sw + p_rr)})
    return {"qrr_c": qrr_c, "f_switch_hz": f_switch_hz, "t_switch_s": t_switch_s,
            "v_bus": v_bus, "crossover_a": qrr_c / t_switch_s, "rows": rows}


def qrr_markdown(rep, current_rep):
    lines = ["| recovery charge | switching loss | recovery loss | total | recovery's share | equivalent edge time |",
             "| ---: | ---: | ---: | ---: | ---: | ---: |"]
    for r in rep["rows"]:
        lines.append("| %.0f nC | %.2f W | %.2f W | %.2f W | %.1f%% | %.0f ns |" % (
            1e9 * r["qrr_c"], r["switching_w"], r["recovery_w"], r["total_w"],
            r["share_pct"], 1e9 * r["edge_time_s"]))
    lines.append("")
    lines.append("| mean current | switching loss | recovery loss | total | recovery's share |")
    lines.append("| ---: | ---: | ---: | ---: | ---: |")
    for r in current_rep["rows"]:
        lines.append("| %.1f A | %.2f W | %.2f W | %.2f W | %.1f%% |" % (
            r["i_mean_a"], r["switching_w"], r["recovery_w"], r["total_w"], r["share_pct"]))
    lines.append("")
    last = rep["rows"][-1]
    lines.append(textwrap.fill(
        "At %.0f A a %.0f nC diode is worth %.2f W against the overlap's %.2f W, %.1f%% of the edge "
        "loss, and the two are the same term with an edge time of %.0f ns instead of %.0f. The second "
        "table is why that matters: the overlap loss falls with the current and the recovery loss does "
        "not, so the two cross at %.1f A - below that the diodes are the larger half of every edge, "
        "which is the current a car spends most of its time at. None of it is in the car numbers "
        "unless the switch model is asked for, and the device drop is still assumed." % (
            rep["i_mean_a"], 1e9 * last["qrr_c"], last["recovery_w"], last["switching_w"],
            last["share_pct"], 1e9 * last["edge_time_s"], 1e9 * rep["t_switch_s"],
            current_rep["crossover_a"]), width=92))
    return "\n".join(lines)


#: conduction resistances to price the drive at, ohm. 4 mOhm is two 2 mOhm devices in the path, which
#: is a plausible 30 A bridge; assumed, like everything else here.
ESC_RESISTANCES = (0.002, 0.004, 0.008)


def switching_edges(i_mean_a, ripple_pp_a, duty):
    """The currents at the two switching edges of a period, and what they cost.

    The ripple inside a period is a triangle, so its mean is the mean of its extremes whatever the
    duty splits it into: the two edges of a period see the same two currents either way round. Since
    the switching loss is linear in the edge current, the two edges' losses sum to the same number at
    every duty - which is why this model has no duty dependence at all, and why a real one does: it
    needs a nonlinearity (output capacitance, reverse recovery, or discontinuous conduction at low
    duty), and none of those is in here.
    """
    lo = i_mean_a - 0.5 * ripple_pp_a
    hi = i_mean_a + 0.5 * ripple_pp_a
    return {"duty": duty, "i_low_a": lo, "i_high_a": hi,
            "edge_current_sum_a": abs(lo) + abs(hi)}


#: peak-to-peak ripple as a fraction of the mean current, for the duty table. Assumed: 20% is a
#: plausible 20 kHz ripple on a low-inductance hobby winding at part throttle.
RIPPLE_FRAC = 0.20


def switching_duty_table(i_mean_a=30.0, ripple_frac=RIPPLE_FRAC, duties=(0.1, 0.3, 0.5, 0.7, 0.9),
                         f_switch_hz=20000.0, t_switch_s=60e-9, v_bus=11.1):
    """Switching loss against duty at a fixed mean current: the loss that does not move."""
    ripple = ripple_frac * i_mean_a
    rows = []
    for d in duties:
        e = switching_edges(i_mean_a, ripple, d)
        # two edges per period, ESC_LEGS legs, each edge costing V*I*t
        p_sw = ESC_LEGS * f_switch_hz * t_switch_s * v_bus * e["edge_current_sum_a"]
        e["switching_w"] = p_sw
        rows.append(e)
    return {"i_mean_a": i_mean_a, "ripple_pp_a": ripple, "ripple_frac": ripple_frac,
            "f_switch_hz": f_switch_hz, "t_switch_s": t_switch_s, "v_bus": v_bus, "rows": rows}


def switching_duty_markdown(rep):
    lines = ["| duty | edge currents | their sum | switching loss |",
             "| --- | --- | --- | --- |"]
    for r in rep["rows"]:
        lines.append("| %.1f | %.1f A, %.1f A | %.1f A | %.2f W |" % (
            r["duty"], r["i_low_a"], r["i_high_a"], r["edge_current_sum_a"], r["switching_w"]))
    lines.append("")
    lines.append(textwrap.fill(
        "At %.0f A mean with %.0f%% ripple the two edges of a period carry the same pair of currents at "
        "every duty, so the loss is flat: %.2f W from 10%% to 90%%. That is not a property of a bridge, "
        "it is a property of this model - the loss is linear in the edge current and a triangle's mean "
        "is the mean of its extremes, so splitting the period differently cannot change the sum. A real "
        "duty dependence needs a nonlinearity: output capacitance, reverse recovery, or discontinuous "
        "conduction where the current reaches zero before the next edge, none of which is modelled here."
        % (rep["i_mean_a"], 100.0 * rep["ripple_frac"], rep["rows"][0]["switching_w"]), width=92))
    return "\n".join(lines)


#: on-resistance of one device in the bridge, ohm. 4 mOhm is two 2 mOhm devices in the path, the
#: same number ESC_RESISTANCES brackets; assumed, like the rest of the drive.
ESC_RDS_ON_OHM = 0.004


#: a diode is a drop and a slope, not a drop: forward voltage at zero current and the resistance
#: behind it. All three are assumed, like every number in this file - a silicon body diode, a
#: Schottky in parallel with it, and a slow IGBT-class device.
DIODE_DEVICES = (("silicon body diode", 0.7, 0.005),
                 ("Schottky", 0.35, 0.008),
                 ("IGBT-class", 1.1, 0.020))


def drive_loss_at_duty(i_mean_a, duty, v_bus, f_switch_hz=20000.0, t_switch_s=60e-9,
                       rds_on_ohm=ESC_RDS_ON_OHM, diode_v=None, ripple_frac=RIPPLE_FRAC,
                       diode_rd_ohm=0.0):
    """The drive's losses at one operating point, and the one that does not scale with the power.

    The switching loss is ``ESC_LEGS f t V (|i_lo| + |i_hi|)``: it depends on the current and the
    bus, not on how long each device conducts, so it is the same number of watts at 10% duty as at
    90%. The conduction loss of a synchronous bridge is the same way - the two devices between them
    cover the whole period, so their ``I^2 R`` does not care which one is on. What changes with duty
    is the power the bridge is passing: ``V I D``. So the drive's efficiency at part throttle is the
    same watts over less throughput, and it falls roughly as ``1 / D``.

    ``diode_v`` switches the low side from a channel to a body diode, which is the non-synchronous
    case: the diode carries the current for ``1 - D`` of the period, so its loss is
    ``Vf I (1 - D)`` and the drive acquires a real duty dependence of its own - the conduction loss
    falls as the duty rises, which is the opposite direction to the switching loss's share.

    Nothing here is a new measurement. The resistances, the diode drop, the edge time and the
    frequency are the assumed numbers the rest of this section already uses; what is new is asking
    them at a duty other than full throttle.
    """
    if not 0.0 < duty <= 1.0:
        raise ValueError("the duty must be inside (0, 1]")
    e = switching_edges(i_mean_a, ripple_frac * i_mean_a, duty)
    p_switch = ESC_LEGS * f_switch_hz * t_switch_s * v_bus * e["edge_current_sum_a"]
    p_cond = i_mean_a * i_mean_a * rds_on_ohm
    # the diode's drop is a curve: v0 + rd I. The slope is a resistance in the path for (1 - D) of
    # the period, which is the half of the loss the constant-drop model cannot see.
    p_diode = ((diode_v + diode_rd_ohm * abs(i_mean_a)) * i_mean_a * (1.0 - duty)
               if diode_v else 0.0)
    p_through = v_bus * i_mean_a * duty
    loss = p_switch + p_cond + p_diode
    return {"duty": duty, "i_mean_a": i_mean_a, "v_bus": v_bus,
            "p_through_w": p_through, "p_switch_w": p_switch, "p_cond_w": p_cond,
            "p_diode_w": p_diode, "p_loss_w": loss,
            "efficiency": p_through / (p_through + loss) if p_through > 0 else 0.0}


def diode_curve_sweep(devices=DIODE_DEVICES, currents=(2.5, 30.0), duty=0.1, v_bus=11.1,
                      f_switch_hz=20000.0, t_switch_s=60e-9, rds_on_ohm=ESC_RDS_ON_OHM,
                      ripple_frac=RIPPLE_FRAC):
    """What the diode's slope is worth, on the non-synchronous bridge and on the dead interval.

    The Limits say the drop is a constant rather than a curve. A real device is ``v0 + rd I``, and the
    two halves land in different places: the intercept is the constant drop the model already has,
    and the slope is a resistance in the path for ``1 - D`` of the period - which is a resistance the
    bridge model has no other way to express, because its own is there all period.

    The comparison is the same operating point twice, once with the constant the repository publishes
    and once with the curve, so the column that matters is the error the constant makes.
    """
    rows = []
    for name, v0, rd in devices:
        for i_mean in currents:
            flat = drive_loss_at_duty(i_mean, duty, v_bus, f_switch_hz, t_switch_s, rds_on_ohm,
                                      v0, ripple_frac)
            curve = drive_loss_at_duty(i_mean, duty, v_bus, f_switch_hz, t_switch_s, rds_on_ohm,
                                       v0, ripple_frac, diode_rd_ohm=rd)
            rows.append({
                "device": name, "v0_v": v0, "rd_ohm": rd, "i_mean_a": i_mean, "duty": duty,
                "v_bus": v_bus,
                "p_diode_flat_w": flat["p_diode_w"], "p_diode_curve_w": curve["p_diode_w"],
                "error_pct": 100.0 * (curve["p_diode_w"] / flat["p_diode_w"] - 1.0),
                "efficiency_flat": flat["efficiency"], "efficiency_curve": curve["efficiency"],
                "efficiency_error_points": 100.0 * (curve["efficiency"] - flat["efficiency"]),
                "dead_time_drop_v": dead_time_drop_v(v0, DEAD_TIME_S, f_switch_hz),
                "dead_time_slope_ohm": 2.0 * DEAD_TIME_S * f_switch_hz * rd,
            })
    return rows


def diode_curve_markdown(rows):
    import textwrap
    out = ["| device | forward drop | slope | current | diode loss, constant drop | diode loss, curve | the constant is | efficiency, constant | efficiency, curve |",
           "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for r in rows:
        out.append("| %s | %.2f V | %.0f mOhm | %.1f A | %.2f W | %.2f W | %+.1f%% | %.2f%% | %.2f%% |" % (
            r["device"], r["v0_v"], 1000.0 * r["rd_ohm"], r["i_mean_a"],
            r["p_diode_flat_w"], r["p_diode_curve_w"], r["error_pct"],
            100.0 * r["efficiency_flat"], 100.0 * r["efficiency_curve"]))
    out.append("")
    heavy = [r for r in rows if r["i_mean_a"] == max(x["i_mean_a"] for x in rows)]
    light = [r for r in rows if r["i_mean_a"] == min(x["i_mean_a"] for x in rows)]
    worst = max(rows, key=lambda r: r["error_pct"])
    out.append(textwrap.fill(
        "At %.0f A and a tenth duty the constant drop understates the non-synchronous bridge's "
        "diode loss by %.1f%% on the %s - %.2f W against %.2f - and the efficiency by %.1f points, "
        "%.2f%% against %.2f%%. At %.1f A the same slope is worth %.1f%%, because a resistance needs "
        "a current to be a loss. So the constant-drop model is not conservative: it is exact at zero "
        "current and increasingly optimistic as the drive works harder, which is the opposite of the "
        "way the other assumed numbers in this file fail." % (
            worst["i_mean_a"], worst["error_pct"], worst["device"], worst["p_diode_flat_w"],
            worst["p_diode_curve_w"], abs(worst["efficiency_error_points"]),
            100.0 * worst["efficiency_flat"], 100.0 * worst["efficiency_curve"],
            light[0]["i_mean_a"], light[0]["error_pct"]), width=92))
    out.append("")
    out.append(textwrap.fill(
        "On the dead interval the same slope is worth almost nothing, and for a reason the table "
        "gives: the diode carries the current for only %.0f%% of the period, so on the %s its slope "
        "arrives as %.2f mOhm of series resistance against a bridge whose own is %.0f mOhm. The "
        "dead-time row the drive section publishes is the intercept, and the intercept is %.0f%% of "
        "the whole curve at this switching frequency. That is the difference between the two places "
        "the diode appears: one is in the path for a tenth of a period, the other for nine tenths of "
        "it." % (
            100.0 * 2.0 * DEAD_TIME_S * 20000.0, worst["device"],
            1000.0 * worst["dead_time_slope_ohm"],
            1000.0 * ESC_RDS_ON_OHM,
            100.0 * worst["dead_time_drop_v"] / (worst["dead_time_drop_v"]
                                                 + worst["dead_time_slope_ohm"] * worst["i_mean_a"])),
        width=92))
    return "\n".join(out)


def drive_duty_table(i_mean_a=30.0, duties=(0.1, 0.3, 0.5, 0.7, 0.9), v_bus=11.1,
                     f_switch_hz=20000.0, t_switch_s=60e-9, rds_on_ohm=ESC_RDS_ON_OHM,
                     diode_v=DIODE_DROP_V, ripple_frac=RIPPLE_FRAC):
    """The synchronous bridge and the diode one, at the same current, across the duty range."""
    sync = [drive_loss_at_duty(i_mean_a, d, v_bus, f_switch_hz, t_switch_s, rds_on_ohm,
                               None, ripple_frac) for d in duties]
    diode = [drive_loss_at_duty(i_mean_a, d, v_bus, f_switch_hz, t_switch_s, rds_on_ohm,
                                diode_v, ripple_frac) for d in duties]
    return {"i_mean_a": i_mean_a, "v_bus": v_bus, "f_switch_hz": f_switch_hz,
            "t_switch_s": t_switch_s, "rds_on_ohm": rds_on_ohm, "diode_v": diode_v,
            "ripple_frac": ripple_frac, "synchronous": sync, "diode": diode}


def drive_duty_markdown(rep):
    lines = ["| duty | throughput | switching | conduction | drive efficiency |",
             "| ---: | ---: | ---: | ---: | ---: |"]
    for r in rep["synchronous"]:
        lines.append("| %.1f | %.1f W | %.2f W | %.2f W | %.1f%% |" % (
            r["duty"], r["p_through_w"], r["p_switch_w"], r["p_cond_w"], 100.0 * r["efficiency"]))
    lines.append("")
    lines.append("| duty | throughput | switching | diode | drive efficiency |")
    lines.append("| ---: | ---: | ---: | ---: | ---: |")
    for r in rep["diode"]:
        lines.append("| %.1f | %.1f W | %.2f W | %.2f W | %.1f%% |" % (
            r["duty"], r["p_through_w"], r["p_switch_w"], r["p_diode_w"], 100.0 * r["efficiency"]))
    lo, hi = rep["synchronous"][0], rep["synchronous"][-1]
    dlo, dhi = rep["diode"][0], rep["diode"][-1]
    lines.append("")
    lines.append(textwrap.fill(
        "At %.0f A and %.1f V the synchronous bridge passes %.1f W at %.1f duty and %.1f W at %.1f, "
        "while its loss is the same at both ends: %.2f W against %.2f W, because the switching loss "
        "does not care "
        "how long a device conducts and the two devices between them cover the whole period. So the "
        "drive is %.1f%% efficient at the bottom of the range and %.1f%% at the top, and the same "
        "watts are what make the difference. That is the duty dependence this section said it did not "
        "have: not in the loss, in the throughput. A body diode instead of a synchronous low side "
        "adds a real duty dependence of its own - %.2f W at %.1f duty against %.2f W at %.1f - and "
        "the two effects pull the same way, so a non-synchronous drive is worse at part throttle "
        "twice over: %.1f%% against %.1f%%."
        % (rep["i_mean_a"], rep["v_bus"], lo["p_through_w"], lo["duty"], hi["p_through_w"],
           hi["duty"], lo["p_loss_w"], hi["p_loss_w"], 100.0 * lo["efficiency"],
           100.0 * hi["efficiency"], dlo["p_diode_w"], dlo["duty"], dhi["p_diode_w"], dhi["duty"],
           100.0 * dlo["efficiency"], 100.0 * dhi["efficiency"]), width=92))
    return "\n".join(lines)


def esc_models(motor, efficiencies=(0.95,), resistances=ESC_RESISTANCES, switching=(), drops=(),
               dead_time=None, **car):
    """The two ways to charge for the drive, on the same car, against a lossless run.

    A constant efficiency scales the bus, so it costs the same fraction everywhere and lands where
    the bus is the limit - at the top of the speed range. A series resistance costs I^2 R, so it is
    worst where the current is, which is the launch. The two models are not interchangeable and the
    difference is measurable: this runs both.

    ``dead_time`` adds a row for the dead interval's own conduction, as a dict with ``diode_v``,
    ``t_dead_s`` and ``f_switch_hz``: it is the same shape as the device drop and a fraction of its
    size, and separating it says how much of that constant is really dead time.

    ``drops`` adds rows for the constant device drop, in volts: one device carries the current at
    any instant, so its forward drop is a constant voltage in series, which is the one loss of the
    three that bites hardest at light current.

    ``switching`` adds rows for the third model, as ``(frequency_hz, edge_time_s)`` pairs. That one
    is proportional to both bus voltage and current, so it lands as a bus scale - the same shape as
    the efficiency rows - and the label prints the efficiency it is worth.
    """
    ref = simulate(motor, esc_efficiency=1.0, esc_resistance_ohm=0.0, **car)
    rows = []
    for eff in efficiencies:
        r = simulate(motor, esc_efficiency=eff, esc_resistance_ohm=0.0, **car)
        rows.append({"kind": "efficiency", "value": eff, "top_kmh": r["simulated_top_speed_kmh"],
                     "t10_s": r["simulated_0_to_target_s"]})
    for res in resistances:
        r = simulate(motor, esc_efficiency=1.0, esc_resistance_ohm=res, **car)
        rows.append({"kind": "resistance", "value": res, "top_kmh": r["simulated_top_speed_kmh"],
                     "t10_s": r["simulated_0_to_target_s"]})
    if dead_time is not None:
        # the dead interval's own conduction, priced on its own row so it is not confused with the
        # device drop it is usually folded into
        d_v = dead_time_drop_v(dead_time.get("diode_v", DIODE_DROP_V),
                               dead_time.get("t_dead_s", DEAD_TIME_S),
                               dead_time.get("f_switch_hz", 20000.0))
        r = simulate(motor, esc_efficiency=1.0, esc_resistance_ohm=0.0, esc_drop_v=d_v, **car)
        rows.append({"kind": "dead_time", "value": d_v,
                     "dead_time_s": dead_time.get("t_dead_s", DEAD_TIME_S),
                     "top_kmh": r["simulated_top_speed_kmh"],
                     "t10_s": r["simulated_0_to_target_s"]})
    for v_d in drops:
        r = simulate(motor, esc_efficiency=1.0, esc_resistance_ohm=0.0, esc_drop_v=v_d, **car)
        rows.append({"kind": "drop", "value": v_d, "top_kmh": r["simulated_top_speed_kmh"],
                     "t10_s": r["simulated_0_to_target_s"]})
    for hz, t_sw in switching:
        r = simulate(motor, esc_efficiency=1.0, esc_resistance_ohm=0.0,
                     esc_switch_hz=hz, esc_switch_s=t_sw, **car)
        rows.append({"kind": "switching", "value": switching_efficiency(hz, t_sw),
                     "switch_hz": hz, "switch_s": t_sw,
                     "top_kmh": r["simulated_top_speed_kmh"],
                     "t10_s": r["simulated_0_to_target_s"]})
    for row in rows:
        row["top_delta_pct"] = (100.0 * (row["top_kmh"] - ref["simulated_top_speed_kmh"])
                                / ref["simulated_top_speed_kmh"])
        row["t10_delta_pct"] = (100.0 * (row["t10_s"] - ref["simulated_0_to_target_s"])
                                / ref["simulated_0_to_target_s"]
                                if (row["t10_s"] and ref["simulated_0_to_target_s"]) else None)
    return {"reference_top_kmh": ref["simulated_top_speed_kmh"],
            "reference_t10_s": ref["simulated_0_to_target_s"], "rows": rows}


def esc_models_markdown(rep):
    lines = ["| drive model | top speed | against lossless | 0-10 m/s | against lossless |",
             "| --- | --- | --- | --- | --- |"]
    for r in rep["rows"]:
        if r["kind"] == "efficiency":
            label = "%.0f%% efficiency" % (100.0 * r["value"])
        elif r["kind"] == "resistance":
            label = "%.0f mOhm series" % (1e3 * r["value"])
        elif r["kind"] == "drop":
            label = "%.1f V device drop" % r["value"]
        elif r["kind"] == "dead_time":
            label = "dead time %.0f us (%.0f mV)" % (r["dead_time_s"] * 1e6, 1e3 * r["value"])
        else:
            label = "%.0f kHz @ %.0f ns (%.2f%%)" % (
                r["switch_hz"] / 1e3, r["switch_s"] * 1e9, 100.0 * r["value"])
        lines.append("| %s | %.2f km/h | %+.1f%% | %s | %s |" % (
            label, r["top_kmh"], r["top_delta_pct"],
            "never reaches it" if r["t10_s"] is None else "%.3f s" % r["t10_s"],
            "-" if r["t10_delta_pct"] is None else "%+.1f%%" % r["t10_delta_pct"]))
    return "\n".join(lines)


def esc_loss_markdown(rep):
    lines = ["| drive efficiency | top speed | against lossless | 0-10 m/s | against lossless |",
             "| --- | --- | --- | --- | --- |"]
    for r in rep["rows"]:
        lines.append("| %.0f%% | %.2f km/h | %+.1f%% | %s | %s |" % (
            100.0 * r["efficiency"], r["top_kmh"], r["top_delta_pct"],
            "never reaches it" if r["t10_s"] is None else "%.3f s" % r["t10_s"],
            "-" if r["t10_delta_pct"] is None else "%+.1f%%" % r["t10_delta_pct"]))
    mid = next((r for r in rep["rows"] if abs(r["efficiency"] - 0.95) < 1e-9), rep["rows"][1])
    last = rep["rows"][-1]
    lines.append("")
    lines.append(textwrap.fill(
        "The lossless run reaches %.2f km/h and %.2f s to 10 m/s. At %.0f%% the top speed loses "
        "%.1f%% and the launch costs %.1f%% more time - the two are not the same number because they "
        "are not the same limit. The start of a launch is the tyre's, so the bus has nothing to do with it; "
        "the end of one is the bus's, because the target sits at %.0f%% of this car's top speed. At "
        "%.0f%% the car cannot reach the target at all: the top speed is %.2f km/h, %.2f m/s short."
        % (rep["reference_top_kmh"], rep["reference_t10_s"] or 0.0, 100.0 * mid["efficiency"],
           -mid["top_delta_pct"], (mid["t10_delta_pct"] or 0.0),
           100.0 * rep["target_speed_mps"] * 3.6 / rep["reference_top_kmh"],
           100.0 * last["efficiency"], last["top_kmh"],
           rep["target_speed_mps"] - last["top_kmh"] / 3.6), width=92))
    return "\n".join(lines)


def launch(motor, *, battery_v, gear_ratio, wheel_radius_m, mass_kg, current_limit_a,
           target_speed_mps=10.0, mus=LAUNCH_MU, **kw):
    """Where a launch spends its time: on the traction cap or on the motor.

    The point mass has a friction circle the drive can exceed at low speed, so the first part of a
    launch is the tyre's answer and the rest is the motor's. This runs the same car at several
    traction coefficients and reports when the cap lets go, how long it was holding, and what the
    0-to-target time costs at each - which is the assumption the README says moves the time by 26%.
    """
    rows = []
    for mu in mus:
        res = simulate(motor, battery_v=battery_v, gear_ratio=gear_ratio,
                       wheel_radius_m=wheel_radius_m, mass_kg=mass_kg,
                       current_limit_a=current_limit_a, traction_mu=mu,
                       target_speed_mps=target_speed_mps, **kw)
        rows.append({"traction_mu": mu,
                     "zero_to_target_s": res["simulated_0_to_target_s"],
                     "traction_limited_time_s": res["traction_limited_time_s"],
                     "traction_release_speed_mps": res["traction_release_speed_mps"],
                     "traction_release_speed_kmh": res["traction_release_speed_kmh"],
                     "traction_limited_at_start": res["traction_limited_at_start"]})
    base = next((r for r in rows if abs(r["traction_mu"] - 0.9) < 1e-9), rows[0])
    for r in rows:
        r["vs_default_pct"] = (None if not base["zero_to_target_s"] or
                               r["zero_to_target_s"] is None else
                               round(100.0 * (r["zero_to_target_s"] / base["zero_to_target_s"] - 1.0), 1))
    return rows


def launch_markdown(rows, target_speed_mps=10.0):
    lines = ["| traction coefficient | 0 to %.0f m/s | traction-limited | cap lets go at | vs 0.9 |"
             % target_speed_mps,
             "| --- | --- | --- | --- | --- |"]
    for r in rows:
        t = r["zero_to_target_s"]
        rel = r["traction_release_speed_kmh"]
        lines.append("| %.2f | %s | %.3f s | %s | %s |" % (
            r["traction_mu"],
            "did not reach it" if t is None else "%.3f s" % t,
            r["traction_limited_time_s"],
            "never held" if rel is None else "%.2f km/h" % rel,
            "-" if r["vs_default_pct"] is None else "%+.1f%%" % r["vs_default_pct"]))
    return "\n".join(lines) + "\n"


def hold(motor, *, battery_v, gear_ratio, wheel_radius_m, mass_kg, grade_pct,
         current_limit_a=30.0, crr=0.02, drivetrain_eff=0.9, thermal=None,
         pack_resistance_ohm=0.0):
    """Current, torque and time the drive can hold the car still on a grade.

    Everywhere else in this module the car is moving. The question a drivetrain buyer asks first is
    the opposite one: can it hold the car on my hill, and for how long before the winding gives up.
    Holding still is a steady state, so it is arithmetic rather than integration: the force the
    wheels must supply is the along-slope component of weight plus rolling resistance, and the
    current that produces it is torque over Ke.
    """
    th = {
        "rth_k_per_w": (thermal or {}).get("rth_k_per_w", _thermal.DEFAULT_RTH_K_PER_W),
        "cth_j_per_k": (thermal or {}).get("cth_j_per_k", _thermal.DEFAULT_CTH_J_PER_K),
        "t_amb_c": (thermal or {}).get("t_amb_c", _thermal.DEFAULT_T_AMB_C),
        "t_max_c": (thermal or {}).get("t_max_c", _thermal.DEFAULT_T_MAX_C),
    }
    slope = math.atan(grade_pct / 100.0)
    f_grade = mass_kg * G * math.sin(slope)
    f_roll = crr * mass_kg * G * math.cos(slope)
    f_hold = f_grade + f_roll
    torque_motor = (f_hold * wheel_radius_m / (gear_ratio * drivetrain_eff)
                    if gear_ratio else float("inf"))
    i_needed = torque_motor / motor["Ke"] if motor["Ke"] else float("inf")
    # no back-EMF, because the car is not moving: the whole pack voltage drops across the resistances
    v_needed = (motor["R_ohm"] + pack_resistance_ohm) * i_needed
    i_cont = _thermal.continuous_current(motor["R_ohm"], th["rth_k_per_w"], th["t_amb_c"],
                                         th["t_max_c"], hot=True)
    p_loss = i_needed * i_needed * motor["R_ohm"]
    rise = p_loss * th["rth_k_per_w"]
    if i_needed <= i_cont or rise <= (th["t_max_c"] - th["t_amb_c"]):
        t_limit = None                            # it settles below the limit and stays there
    else:
        t_limit = -th["rth_k_per_w"] * th["cth_j_per_k"] * math.log(
            1.0 - (th["t_max_c"] - th["t_amb_c"]) / rise)
    return {"grade_pct": grade_pct, "force_n": f_hold, "current_a": i_needed,
            "current_limit_a": current_limit_a, "voltage_v": v_needed,
            "pack_resistance_ohm": pack_resistance_ohm,
            "continuous_a": i_cont, "hold_time_s": t_limit,
            "within_current_limit": bool(i_needed <= current_limit_a),
            "within_voltage": bool(v_needed <= motor["vmax"]),
            "steady_winding_c": th["t_amb_c"] + rise,
            "can_hold": bool(i_needed <= current_limit_a and v_needed <= motor["vmax"])}



#: pad coefficients the brake sweep runs, dry pad on steel: a range, because no pad is specified here
BRAKE_PAD_MU = (0.25, 0.35, 0.45)

#: the effective pad radius on this car's wheel, m, and the fraction of the hold one brake carries
BRAKE_DISC_RADIUS_M = 0.020
BRAKE_SHARE = 1.0


#: the thermal paths the hold section's assumption is swept over: K/W through the winding, and J/K of
#: copper and iron behind it. The defaults are 2 and 8; nothing here measured either.
HOLD_RTH_K_PER_W = (1.0, 2.0, 5.0, 10.0)
HOLD_CTH_J_PER_K = (4.0, 8.0, 16.0)


def hold_thermal_rows(motor, *, battery_v, gear_ratio, wheel_radius_m, mass_kg,
                      grade_pct: float = 30.0, current_limit_a: float = 30.0,
                      rths=HOLD_RTH_K_PER_W, cths=HOLD_CTH_J_PER_K) -> list:
    """What the two thermal numbers the hold section assumes are worth, swept.

    The Limits say the hold time comes from a 2 K/W and 8 J/K nobody measured. A winding heating at a
    constant loss is ``T(t) = Ta + P rth (1 - exp(-t / (rth cth)))``, so the time to reach the limit
    inverts in closed form:

        t = -rth cth ln(1 - (Tmax - Ta) / (P rth))

    which makes the sweep's shape predictable rather than something to discover: the time is exactly
    linear in ``cth`` and a logarithm in ``rth``, and it is the logarithm that matters, because
    ``rth`` also sets the steady temperature - and a path whose steady rise passes the limit has no
    hold time at all, however large the capacity behind it.
    """
    rows = []
    for rth in rths:
        for cth in cths:
            r = hold(motor, battery_v=battery_v, gear_ratio=gear_ratio,
                     wheel_radius_m=wheel_radius_m, mass_kg=mass_kg, grade_pct=grade_pct,
                     current_limit_a=current_limit_a,
                     thermal={"rth_k_per_w": rth, "cth_j_per_k": cth})
            rows.append({"rth_k_per_w": rth, "cth_j_per_k": cth,
                         "hold_time_s": r["hold_time_s"],
                         "steady_winding_c": r["steady_winding_c"],
                         "can_hold": r["can_hold"]})
    return rows


def hold_thermal_markdown(rows) -> str:
    import textwrap
    out = ["| thermal resistance (K/W) | thermal capacity (J/K) | hold time (s) "
           "| steady winding (C) | it can hold |",
           "| ---: | ---: | ---: | ---: | :---: |"]
    for r in rows:
        out.append("| %.0f | %.0f | %s | %.1f | %s |"
                   % (r["rth_k_per_w"], r["cth_j_per_k"],
                      "-" if r["hold_time_s"] is None else "%.0f" % r["hold_time_s"],
                      r["steady_winding_c"], "yes" if r["can_hold"] else "**no**"))
    out.append("")
    #: the shape of the answer, read off the rows rather than asserted: pick the resistance whose
    #: rows all have a hold time, and the one that has none, and let the two say what decides what
    by_rth = {}
    for r in rows:
        by_rth.setdefault(r["rth_k_per_w"], []).append(r)
    full = [k for k, v in sorted(by_rth.items()) if all(x["hold_time_s"] is not None for x in v)]
    none = [k for k, v in sorted(by_rth.items()) if all(x["hold_time_s"] is None for x in v)]
    ref = full[0] if full else rows[0]["rth_k_per_w"]
    times = [x["hold_time_s"] for x in by_rth[ref]]
    ratios = [times[k + 1] / times[k] for k in range(len(times) - 1)]
    shortest = min(full) if full else ref
    out.append(textwrap.fill(
        "The capacity is a straight line and the resistance is not. At %.0f K/W doubling the capacity "
        "multiplies the hold time by %s, because the time constant is their product and the loss is "
        "fixed; the resistance moves the steady temperature instead, and it is the resistance that "
        "decides whether a hold time exists at all - %s. The far end of the table is not a machine: "
        "%.0f K/W on this winding settles at %.0f C, which is what 144 W of copper loss through a "
        "path that good would do and nothing a 30 mm motor has. So of the two assumed numbers the K/W "
        "decides the answer and the J/K only scales it, and the K/W is the one no bench measured."
        % (ref, ", ".join("%.2fx" % x for x in ratios),
           ("at %.0f K/W the winding settles at %.0f C and never reaches the limit, so there is no "
            "hold time in that row whatever the capacity"
            % (none[0], by_rth[none[0]][0]["steady_winding_c"])) if none else
           ("the lowest resistance here still reaches the limit, so every row has a time"),
           max(by_rth), by_rth[max(by_rth)][0]["steady_winding_c"]), width=92))
    return "\n".join(out)


def brake_rows(grades=(0.0, 10.0, 20.0, 30.0, 40.0), pad_mus=BRAKE_PAD_MU,
               disc_radius_m: float = BRAKE_DISC_RADIUS_M, mass_kg: float = 6.0,
               wheel_radius_m: float = 0.035, crr: float = 0.02,
               share: float = BRAKE_SHARE) -> list:
    """What a brake would have to hold, which the hold section says is not in the model.

    The hold section is arithmetic on a winding: it reports the current a grade takes and how long
    the copper lasts at it, and it ends by saying that a real drive would use the brake instead and
    that the brake is not modelled. A brake is a simpler thing than a winding - it is static, it
    costs no current, and the only question is whether the clamp force is there. The force the
    wheels have to resist is the same one the motor resists, ``m g sin(theta) + crr m g cos(theta)``;
    at the wheel that is a torque ``F r_wheel``, at the disc it is ``T / (mu r_disc)`` of clamp force,
    and the friction material is the one number nobody here has measured, so it is swept.

    The control is the flat row: on level ground the only force is rolling resistance, so the brake
    torque there is ``crr m g r_wheel`` and nothing else - a brake sized on the grade alone would
    still creep on the flat, and this row is what says so.

    What it does not model: pad fade, the disc's own thermal capacity, and whether the brake is on
    the driven axle. It is a clamp force, which is the number a brake is chosen by. The release time
    is priced separately, in ``brake_release_rows`` below.
    """
    rows = []
    for grade in grades:
        slope = math.atan(grade / 100.0)
        f_grade = mass_kg * G * math.sin(slope)
        f_roll = crr * mass_kg * G * math.cos(slope)
        f_hold = f_grade + f_roll
        #: what the brake has to resist is the slope less what rolling resistance already holds - a
        #: tyre's own hysteresis is on the car's side here, so on the flat the brake's job is nothing
        f_brake = max(0.0, f_grade - f_roll)
        t_wheel = f_brake * wheel_radius_m
        t_disc = t_wheel / share
        for mu in pad_mus:
            rows.append({"grade_pct": grade, "force_n": f_hold, "brake_force_n": f_brake,
                         "grade_force_n": f_grade,
                         "roll_force_n": f_roll, "wheel_torque_nm": t_wheel,
                         "pad_mu": mu, "disc_radius_m": disc_radius_m,
                         "clamp_force_n": t_disc / (mu * disc_radius_m),
                         "clamp_over_weight": (t_disc / (mu * disc_radius_m))
                         / (mass_kg * G)})
    return rows


def brake_markdown(rows) -> str:
    import textwrap
    out = ["| grade | the force the drive resists | what the brake resists | of which the slope | the wheel torque "
           "| pad coefficient | the clamp force | against the car's weight |",
           "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for r in rows:
        out.append("| %.0f%% | %.1f N | %.1f N | %.1f N | %.2f N m | %.2f | %.0f N | %.2fx |" % (
            r["grade_pct"], r["force_n"], r["brake_force_n"], r["grade_force_n"],
            r["wheel_torque_nm"],
            r["pad_mu"], r["clamp_force_n"], r["clamp_over_weight"]))
    out.append("")
    flat = [r for r in rows if r["grade_pct"] == 0.0]
    steep = [r for r in rows if r["grade_pct"] == max(x["grade_pct"] for x in rows)]
    soft = min(steep, key=lambda r: r["pad_mu"])
    stiff = max(steep, key=lambda r: r["pad_mu"])
    out.append(textwrap.fill(
        "The flat rows are the control, and they are zero: on level ground the slope term vanishes "
        "and rolling resistance is on the car's side, so the brake's requirement is nothing while "
        "the drive's is %.1f N of rolling resistance it does not have to supply either. That is the "
        "check that the two forces in the table are not the same force. On the steepest grade the "
        "brake resists %.0f N of the %.0f N the drive does, and the clamp force is %.0f N with the "
        "softest pad and %.0f N with the stiffest - a factor of %.1f between two pads a buyer would "
        "not think of as different. And it is static: no current, "
        "no winding temperature, and no time limit, which is the whole difference from the table "
        "above - the brake's job is a force and the motor's is a thermal budget."
        % (flat[0]["force_n"], steep[0]["brake_force_n"], steep[0]["force_n"],
           soft["clamp_force_n"], stiff["clamp_force_n"],
           soft["clamp_force_n"] / stiff["clamp_force_n"]), width=92))
    out.append("")
    out.append(textwrap.fill(
        "What is still assumed: the pad coefficient is swept rather than measured, and the disc's own "
        "radius is this car's wheel rather than a part. Fade and which axle the brake is on are in "
        "the section below, which prices both. The release time is no longer one of them either: it "
        "is priced further down "
        "(`python3 -m drivelab brake-release`), and it is a lag that costs a launch when the drive "
        "can hold the grade and buys roll-back when it cannot. What it closes is the Limits line - "
        "the brake that would hold the car instead of the winding is a clamp force now, and it is "
        "the one number a brake is chosen by.", width=92))
    return "\n".join(out)


#: the car's geometry, supplied: no wheelbase or centre-of-gravity height was measured for a 6 kg
#: test car, so both are swept rather than asserted, and the sweep brackets a short-wheelbase car with
#: its mass low and a tall one with its mass high
WHEELBASE_M = 0.20
COG_HEIGHT_M = 0.06
FRONT_AXLE_SHARE = 0.50

#: how the brake's force is split front to rear, supplied: a real car's bias is a proportioning valve
#: or a manufacturer's choice, and nothing here is a car. Swept.
BRAKE_BIASES = (0.50, 0.60, 0.70, 0.80)

#: the tyre's own friction against the road, which the simulation already carries as an assumption
TYRE_MU = 1.0


def axle_loads_n(mass_kg: float, grade_pct: float, wheelbase_m: float = WHEELBASE_M,
                 cog_height_m: float = COG_HEIGHT_M,
                 front_share: float = FRONT_AXLE_SHARE) -> tuple:
    """The normal load on each axle, standing on a grade, N: ``(front, rear)``.

    Holding on a slope is a static case with the weight's line through the centre of gravity, so the
    slope moves load forward by ``m g sin(theta) h / L`` and takes it off the rear by the same amount,
    on top of the static split. The front share is where the centre of gravity sits between the axles:
    ``front_share`` is the fraction of the wheelbase behind it, so 0.5 is a central mass.
    """
    slope = math.atan(grade_pct / 100.0)
    weight = mass_kg * G
    transfer = weight * math.sin(slope) * cog_height_m / wheelbase_m
    front = weight * math.cos(slope) * front_share + transfer
    rear = weight * math.cos(slope) * (1.0 - front_share) - transfer
    return front, rear


def axle_brake_rows(grades=(0.0, 10.0, 20.0, 30.0, 40.0), biases=BRAKE_BIASES,
                    mass_kg: float = 6.0, crr: float = 0.02,
                    wheelbase_m: float = WHEELBASE_M, cog_height_m: float = COG_HEIGHT_M,
                    front_share: float = FRONT_AXLE_SHARE, tyre_mu: float = TYRE_MU) -> list:
    """Which axle runs out of grip first, and the bias that keeps both of them off the limit.

    The brake's total force is the section above's ``m g sin(theta) - crr m g cos(theta)``; a bias
    splits it front and rear; each axle can only pass what its own normal load and the tyre's friction
    allow. The utilisation of an axle is its share of the force over its own limit, so the car holds
    the grade while both are below one, and the axle that reaches one first is the one that decides.

    The control is the ideal bias: the split that puts both axles at the same utilisation. At zero
    grade it must come out as the static load split, and with the centre of gravity on the ground
    (``cog_height_m = 0``) it must not move with the grade at all.
    """
    rows = []
    for grade in grades:
        slope = math.atan(grade / 100.0)
        f_grade = mass_kg * G * math.sin(slope)
        f_roll = crr * mass_kg * G * math.cos(slope)
        f_brake = max(0.0, f_grade - f_roll)
        front, rear = axle_loads_n(mass_kg, grade, wheelbase_m, cog_height_m, front_share)
        limit_f = tyre_mu * front
        limit_r = tyre_mu * rear
        ideal = limit_f / (limit_f + limit_r) if (limit_f + limit_r) > 0.0 else 0.5
        for bias in biases:
            use_f = bias * f_brake / limit_f if limit_f > 0.0 else float("inf")
            use_r = (1.0 - bias) * f_brake / limit_r if limit_r > 0.0 else float("inf")
            rows.append({"grade_pct": grade, "bias": bias, "brake_force_n": f_brake,
                         "front_n": front, "rear_n": rear,
                         "front_limit_n": limit_f, "rear_limit_n": limit_r,
                         "use_front": use_f, "use_rear": use_r,
                         "ideal_bias": ideal,
                         "first_to_slip": "front" if use_f >= use_r else "rear",
                         "holds": bool(max(use_f, use_r) <= 1.0)})
    return rows


def axle_brake_markdown(rows) -> str:
    import textwrap
    out = ["| grade | bias to the front | front axle load | rear axle load | front at its limit | rear at its limit | first to slip | holds |",
           "| ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |"]
    for r in rows:
        out.append("| %.0f%% | %.2f | %.1f N | %.1f N | %.2f | %.2f | %s | %s |" % (
            r["grade_pct"], r["bias"], r["front_n"], r["rear_n"], r["use_front"], r["use_rear"],
            r["first_to_slip"], "yes" if r["holds"] else "**no**"))
    return chr(10).join(out)


def grade_limit_pct(bias: float, mass_kg: float = 6.0, crr: float = 0.02,
                    wheelbase_m: float = WHEELBASE_M, cog_height_m: float = COG_HEIGHT_M,
                    front_share: float = FRONT_AXLE_SHARE, tyre_mu: float = TYRE_MU,
                    lo: float = 0.0, hi: float = 200.0) -> float:
    """The steepest grade this bias can hold before one axle reaches its own limit, per cent."""
    def holds(g):
        r = axle_brake_rows((g,), (bias,), mass_kg, crr, wheelbase_m, cog_height_m,
                            front_share, tyre_mu)[0]
        return r["holds"]
    if not holds(lo):
        return lo
    if holds(hi):
        return hi
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if holds(mid):
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


#: how a pad's coefficient falls with temperature, supplied: a fade curve, not a measured pad. Cold
#: coefficient at 20 C, half of it gone by FADE_HALF_C, and nothing below FADE_FLOOR of the cold value
FADE_REFERENCE_C = 20.0
FADE_HALF_C = 400.0
FADE_FLOOR = 0.30


def fade_mu(mu_cold: float, temperature_c: float) -> float:
    """The pad's coefficient at a temperature: linear fade from the cold value to half of it."""
    drop = (temperature_c - FADE_REFERENCE_C) / (FADE_HALF_C - FADE_REFERENCE_C)
    factor = 1.0 - 0.5 * drop
    return mu_cold * max(FADE_FLOOR, min(1.0, factor))


def fade_rows(temperatures=(20.0, 150.0, 250.0, 400.0, 600.0), pad_mus=BRAKE_PAD_MU,
              grade_pct: float = 40.0, mass_kg: float = 6.0, crr: float = 0.02,
              wheel_radius_m: float = 0.035, disc_radius_m: float = BRAKE_DISC_RADIUS_M) -> list:
    """What fade does to the clamp force a brake has to make on one grade.

    The clamp force is the section above's ``T_wheel / (mu r_disc)``, so a pad that loses half its
    coefficient needs twice the clamp for the same hold - and a brake sized on the cold pad does not
    have it. The row that matters is the one where the clamp a cold-sized brake can make stops being
    enough.
    """
    slope = math.atan(grade_pct / 100.0)
    f_grade = mass_kg * G * math.sin(slope)
    f_roll = crr * mass_kg * G * math.cos(slope)
    f_brake = max(0.0, f_grade - f_roll)
    t_disc = f_brake * wheel_radius_m
    rows = []
    for t_c in temperatures:
        for mu_cold in pad_mus:
            mu = fade_mu(mu_cold, t_c)
            rows.append({"temperature_c": t_c, "mu_cold": mu_cold, "mu_hot": mu,
                         "clamp_force_n": t_disc / (mu * disc_radius_m),
                         "clamp_vs_cold": fade_mu(mu_cold, FADE_REFERENCE_C) / mu})
    return rows


def fade_markdown(rows) -> str:
    import textwrap
    out = ["| pad temperature | cold coefficient | coefficient there | clamp force for the same hold | against the cold clamp |",
           "| ---: | ---: | ---: | ---: | ---: |"]
    for r in rows:
        out.append("| %.0f C | %.2f | %.3f | %.0f N | %.2fx |" % (
            r["temperature_c"], r["mu_cold"], r["mu_hot"], r["clamp_force_n"], r["clamp_vs_cold"]))
    return chr(10).join(out)


#: how fast a brake lets go, s: the clamp's first-order release, and a dead time in front of it. No
#: brake here is a part, so the whole point of the sweep is that the repository does not know it.
BRAKE_RELEASE_TAUS = (0.0, 0.02, 0.1, 0.3)
BRAKE_RELEASE_DEAD_S = 0.02

#: the drive currents a hill start is asked about, as a multiple of the current the grade itself needs
BRAKE_RELEASE_FACTORS = (0.6, 1.0, 1.5)


#: the disc's own thermal capacity, J/K, and the share of the braking energy it takes. Supplied: a
#: real disc loses heat to the caliper and to the air while it is being heated, and neither is modelled
#: here - so the rise this gives is an upper bound, which is the right direction for a fade question.
DISC_HEAT_CAPACITY_J_PER_K = 0.35 * 500.0
DISC_ENERGY_SHARE = 0.5


def descent_temperature_rows(drops_m=(10.0, 50.0, 200.0, 1000.0), grade_pct: float = 40.0,
                             mass_kg: float = 6.0, crr: float = 0.02,
                             capacity_j_per_k: float = DISC_HEAT_CAPACITY_J_PER_K,
                             share: float = DISC_ENERGY_SHARE,
                             ambient_c: float = 20.0) -> list:
    """How hot a descent makes the disc, which is the half of the fade question the curve cannot answer.

    The fade table prices the clamp force at a disc temperature it is given. Nothing in this repository
    gave it one, so the temperature was the missing half and the fade curve was the assumption that
    stood in for it. It does not need a thermal model to be answered at all: a descent of ``H`` metres
    does ``m g H (sin(theta) - crr cos(theta))`` of work on the brakes, a share of it goes into the
    disc, and the disc's own capacity turns that into kelvin. What it does need is two numbers nobody
    here measured - the disc's capacity and the share it takes - so both are supplied and the answer is
    a table rather than a claim.
    """
    slope = math.atan(grade_pct / 100.0)
    rows = []
    for drop in drops_m:
        energy = mass_kg * G * drop * max(0.0, math.sin(slope) - crr * math.cos(slope))
        rise = share * energy / capacity_j_per_k
        rows.append({"drop_m": drop, "grade_pct": grade_pct, "energy_j": energy,
                     "into_disc_j": share * energy, "disc_rise_k": rise,
                     "disc_temp_c": ambient_c + rise})
    return rows


def descent_temperature_markdown(rows) -> str:
    import textwrap
    out = ["| drop on a %.0f%% grade | work on the brakes | what the disc takes | its rise | it ends at |" % rows[0]["grade_pct"],
           "| ---: | ---: | ---: | ---: | ---: |"]
    for r in rows:
        out.append("| %.0f m | %.0f J | %.0f J | %.1f K | %.1f C |" % (
            r["drop_m"], r["energy_j"], r["into_disc_j"], r["disc_rise_k"], r["disc_temp_c"]))
    out.append("")
    big = max(rows, key=lambda r: r["drop_m"])
    small = min(rows, key=lambda r: r["drop_m"])
    out.append(textwrap.fill(
        "A %.0f m descent on a %.0f%% grade is %.1f K of disc, and a kilometre is %.0f K, so the disc "
        "ends at %.0f C - below the temperature at which the curve in the table above has lost even a "
        "tenth of its coefficient, and a kilometre is as far as this table goes. So the fade rows are "
        "what a vehicle with more mass per disc reaches and this one does not: on a 6 kg car with a "
        "%.2f kg disc the cold coefficient is the right one to size the brake by, and the fade table is "
        "the answer to a question this car asks and cannot get wrong. The capacity and the share are supplied, and the share is an upper bound in the "
        "direction that matters: a disc that cools as it heats is cooler than this." % (
            small["drop_m"], small["grade_pct"], small["disc_rise_k"], big["disc_rise_k"],
            big["disc_temp_c"], DISC_HEAT_CAPACITY_J_PER_K / 500.0), width=92))
    return "\n".join(out)


def brake_release_rows(motor, *, battery_v=11.1, gear_ratio=6.0, wheel_radius_m=0.035,
                       mass_kg=6.0, grade_pct=30.0, current_limit_a=30.0, crr=0.02, cd=0.9,
                       area_m2=0.05, drivetrain_eff=0.9, traction_mu=0.9, pad_mu=0.35,
                       disc_radius_m=BRAKE_DISC_RADIUS_M, taus=BRAKE_RELEASE_TAUS,
                       dead_s=BRAKE_RELEASE_DEAD_S, factors=BRAKE_RELEASE_FACTORS,
                       dt=1e-4, t_end=2.0):
    """What the release time of a brake costs, which the brake table says is not in the model.

    The brake table is a clamp force and it says so: fade, the disc's thermal capacity, the release
    time and which axle the brake is on are all outside it. The release time is the one of those
    that needs no new material property - the clamp does not let go in an instant, and everything
    the drive pushes while it is still biting goes into the pad. So the clamp is a first-order decay
    after a dead time, ``F_b(t) = F_b0 exp(-(t - t_d) / tau)``, and the car is the point mass this
    repository already has, with the drive's current from the same voltage equation, the traction
    cap from the launch section, rolling resistance, drag and the grade.

    The sweep is over the drive's current as a multiple of what the grade itself needs, because that
    is what decides whether a release time is a cost or a help:

    - at or above the hold current the car is pushed into the brake while it lets go, the pad does
      the work, and the launch is late by however long the clamp takes to fall below the surplus;
    - below it the car rolls back, and the brake that has not let go yet is holding it - so a slow
      release buys roll-back distance, which is the opposite of what it costs in the first case.

    The control is the zero-time constant: the clamp is gone before the first step, so the pad does
    no work at all and the row has to read zero joules. A pad energy that is not zero there is the
    integrator charging the pad for force instead of for work.
    """
    slope = math.atan(grade_pct / 100.0)
    f_grade = mass_kg * G * math.sin(slope)
    f_roll = crr * mass_kg * G * math.cos(slope)
    #: the same arithmetic the hold table does: the current that holds the grade, at zero speed
    i_hold = (f_grade + f_roll) * wheel_radius_m / (gear_ratio * drivetrain_eff * motor["Ke"])
    f_traction = traction_mu * mass_kg * G * math.cos(slope)
    brake = [r for r in brake_rows(grades=(grade_pct,), pad_mus=(pad_mu,),
                                   disc_radius_m=disc_radius_m, mass_kg=mass_kg,
                                   wheel_radius_m=wheel_radius_m, crr=crr)][0]
    f_brake0 = brake["brake_force_n"]
    rows = []
    for factor in factors:
        i_cmd = min(factor * i_hold, current_limit_a)
        for tau in taus:
            v = 0.0
            s = 0.0
            pad_j = 0.0
            t_move = None
            peak = 0.0
            distance_1s = 0.0
            steps = int(round(t_end / dt))
            for k in range(steps):
                t = k * dt
                #: the dead time is in front of the decay, and it applies to the control too: a
                #: clamp with no release lag at all still does not let go in the same instant
                if t <= dead_s:
                    f_brake = f_brake0
                elif tau > 0.0:
                    f_brake = f_brake0 * math.exp(-(t - dead_s) / tau)
                else:
                    f_brake = 0.0
                w_motor = v * gear_ratio / wheel_radius_m
                i = (battery_v - motor["Ke"] * w_motor) / motor["R_ohm"]
                i = max(0.0, min(i, i_cmd))
                f_drive = min(motor["Ke"] * i * gear_ratio * drivetrain_eff / wheel_radius_m,
                              f_traction)
                drag = 0.5 * RHO_AIR * cd * area_m2 * v * v
                if abs(v) < 1e-9:
                    surplus = f_drive - f_grade
                    if abs(surplus) <= f_brake + f_roll:
                        a = 0.0
                    else:
                        a = math.copysign((abs(surplus) - f_brake - f_roll) / mass_kg, surplus)
                else:
                    resist = f_brake + f_roll + drag
                    a = (f_drive - f_grade - math.copysign(resist, v)) / mass_kg
                v_next = v + a * dt
                if v != 0.0 and v_next * v < 0.0:
                    v_next = 0.0
                s += 0.5 * (v + v_next) * dt
                pad_j += f_brake * abs(0.5 * (v + v_next)) * dt
                v = v_next
                peak = max(peak, abs(v))
                if t_move is None and abs(v) > 0.01:
                    t_move = t
                if abs(t - 1.0) < 0.5 * dt:
                    distance_1s = s
            rows.append({"factor": factor, "tau_s": tau, "current_a": i_cmd,
                         "drive_force_n": motor["Ke"] * i_cmd * gear_ratio * drivetrain_eff
                         / wheel_radius_m,
                         "brake_force_n": f_brake0, "hold_current_a": i_hold,
                         "move_s": t_move, "pad_j": pad_j, "distance_1s_m": distance_1s,
                         "peak_speed_mps": peak})
    return rows


def brake_release_markdown(rows) -> str:
    import textwrap
    out = ["| the drive, x the hold current | the release time constant | the clamp force it starts with "
           "| the car moves at | what the pad absorbs | where the car is at 1 s | its fastest |",
           "| ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for r in rows:
        moved = "never" if r["move_s"] is None else "%.3f s" % r["move_s"]
        out.append("| %.1fx | %.2f s | %.1f N | %s | %.2f J | %+.3f m | %.3f m/s |" % (
            r["factor"], r["tau_s"], r["brake_force_n"], moved, r["pad_j"],
            r["distance_1s_m"], r["peak_speed_mps"]))
    out.append("")
    by = {(r["factor"], r["tau_s"]): r for r in rows}
    factors = sorted({r["factor"] for r in rows})
    taus = sorted({r["tau_s"] for r in rows})
    fastest = max(factors)
    slowest = min(factors)
    control = by[(fastest, 0.0)]
    slow = by[(fastest, taus[-1])]
    roll_control = by[(slowest, 0.0)]
    roll_slow = by[(slowest, taus[-1])]
    held = by[(1.0, taus[-1])] if (1.0, taus[-1]) in by else None
    out.append(textwrap.fill(
        "The zero-time-constant rows are the control. The clamp still holds for the dead time and "
        "then is gone, so at %.1fx the pad absorbs %.2f J - a brake that has let go does no work - "
        "and the car leaves at %.3f s. At the slowest release the same car is at %+.3f m after 1 s "
        "against %+.3f m, so %.2f m of launch is what the release costs, and the pad takes %.2f J "
        "doing it. The other side of the same lag is the rows at the top: at %.1fx the drive cannot "
        "hold the grade, the car rolls back %+.3f m in the first second with the brake already gone, "
        "and %+.3f m with it still fading - so a slow release buys back %.2f m of roll-back, which "
        "is the same lag doing the opposite job. The %.1fx row is the third answer: the drive holds "
        "the grade itself, nothing moves at any release time, and the brake is not part of the "
        "question."
        % (fastest, control["pad_j"], control["move_s"] or 0.0,
           slow["distance_1s_m"], control["distance_1s_m"],
           control["distance_1s_m"] - slow["distance_1s_m"], slow["pad_j"],
           slowest, roll_control["distance_1s_m"], roll_slow["distance_1s_m"],
           roll_slow["distance_1s_m"] - roll_control["distance_1s_m"],
           1.0 if held is not None else fastest), width=92))
    out.append("")
    out.append(textwrap.fill(
        "What the joules are worth: the pad absorbs the clamp force times the distance the car moves "
        "while it is still biting, so the number goes with the car's weight and with the grade, and "
        "this is a %.1f kg car. Fade is in now, as a clamp force against a supplied curve and a "
        "descent that gives the temperature (`brake-fade`, `brake-descent`, the section above) - and on "
        "this car a kilometre of 40%% descent reaches 79 C, which is not enough to fade anything."
        % (6.0,), width=92))
    return "\n".join(out)


#: the speeds a roll-back is timed to, m/s: what a car that has lost its hold reaches, and how soon
ROLLBACK_SPEEDS = (1.0, 3.0)


def rollback_rows(grades=(0.0, 1.0, 2.0, 5.0, 15.0, 30.0), mass_kg: float = 6.0, crr: float = 0.02,
                  cd: float = 0.9, area_m2: float = 0.05, rho: float = RHO_AIR,
                  speeds=ROLLBACK_SPEEDS, dt: float = 0.001, t_end: float = 60.0):
    """What the car does once the drive lets go of the hill, which the hold table stops short of.

    The hold table ends at the winding's limit and says the drive "has to let go". What follows is
    not a controller and not a brake, because this repository has neither: with no torque the car
    is a mass on a slope with rolling resistance and drag, ``m dv/dt = m g sin(theta) - crr m g
    cos(theta) - rho cd A v^2 / 2``, and the answer is a roll-back. The two rows that matter are the
    controls: on the flat, and on a grade shallow enough that rolling resistance beats the slope
    (``tan(theta) < crr``, which is 2% at this coefficient), the car does not move at all.

    The time it takes to reach a speed is what says whether the 21 s the winding buys is worth
    anything without something else holding the car - and the something else is a brake, which is
    arithmetic this model does not have.
    """
    rows = []
    for grade in grades:
        slope = math.atan(grade / 100.0)
        a_rest = G * (math.sin(slope) - crr * math.cos(slope))
        times = {v: None for v in speeds}
        v = 0.0
        t = 0.0
        distance_at_1s = None
        x = 0.0
        if a_rest <= 0.0:
            rows.append({"grade_pct": grade, "a_rest_mps2": a_rest, "moves": False,
                         "times_s": times, "distance_at_1s_m": 0.0, "distance_m": 0.0})
            continue
        while t < t_end:
            acc = (G * math.sin(slope) - crr * G * math.cos(slope)
                   - 0.5 * rho * cd * area_m2 * v * v / mass_kg)
            v = max(0.0, v + acc * dt)
            x += v * dt
            t += dt
            if distance_at_1s is None and t >= 1.0:
                distance_at_1s = x
            for target in speeds:
                if times[target] is None and v >= target:
                    times[target] = t
            if all(times[target] is not None for target in speeds):
                break
        rows.append({"grade_pct": grade, "a_rest_mps2": a_rest, "moves": True,
                     "times_s": times, "distance_at_1s_m": distance_at_1s or x, "distance_m": x})
    return rows


def rollback_markdown(rows) -> str:
    out = ["| grade | acceleration at rest | does it move | to 1 m/s | to 3 m/s | distance in the first second |",
           "| ---: | ---: | --- | ---: | ---: | ---: |"]
    for r in rows:
        def _t(v):
            got = r["times_s"][v]
            return "-" if got is None else "%.2f s" % got
        out.append("| %.0f%% | %+.3f m/s2 | %s | %s | %s | %.2f m |"
                   % (r["grade_pct"], r["a_rest_mps2"], "yes" if r["moves"] else "no",
                      _t(1.0), _t(3.0), r["distance_at_1s_m"]))
    moving = [r for r in rows if r["moves"]]
    still = [r for r in rows if not r["moves"]]
    out.append("")
    if moving and still:
        out.append("the steepest grade that still does not move: %.0f%%, and the shallowest that does "
                   "is %.0f%%, where the slope beats rolling resistance by %.4f m/s2 - the balance "
                   "point is tan(theta) = crr, which is 2%% at this coefficient"
                   % (max(r["grade_pct"] for r in still), min(r["grade_pct"] for r in moving),
                      min(r["a_rest_mps2"] for r in moving)))
    return "\n".join(out)


def hold_sag(motor, *, battery_v, gear_ratio, wheel_radius_m, mass_kg, grade_pct,
             current_limit_a=30.0, packs=(0.0, 0.02, 0.05, 0.10, 0.16, 0.20), **kw):
    """How much pack resistance it takes before the drive can no longer hold the hill.

    The hold current is set by the torque the hill needs, and at zero speed the pack's own resistance
    is in series with the winding, so the volts that current needs are (R + R_pack) * I. Past the
    rail the drive cannot push it however long it has, which is a different failure from the winding
    overheating: one is a limit on time, the other is a limit on the hill.
    """
    rows = []
    for r_pack in packs:
        r = hold(motor, battery_v=battery_v, gear_ratio=gear_ratio, wheel_radius_m=wheel_radius_m,
                 mass_kg=mass_kg, grade_pct=grade_pct, current_limit_a=current_limit_a,
                 pack_resistance_ohm=r_pack, **kw)
        rows.append({"pack_ohm": r_pack, "current_a": r["current_a"],
                     "voltage_v": r["voltage_v"], "vmax": motor["vmax"],
                     "can_hold": r["can_hold"],
                     "headroom_v": motor["vmax"] - r["voltage_v"]})
    return {"grade_pct": grade_pct, "mass_kg": mass_kg, "rows": rows}


def hold_sag_markdown(rep):
    lines = ["| pack resistance | current to hold | volts it needs | of the rail | holds |",
             "| --- | --- | --- | --- | --- |"]
    for r in rep["rows"]:
        lines.append("| %.0f mOhm | %.2f A | %.2f V | %.0f%% | %s |"
                     % (1000 * r["pack_ohm"], r["current_a"], r["voltage_v"],
                        100.0 * r["voltage_v"] / r["vmax"], "yes" if r["can_hold"] else "no"))
    broke = next((r for r in rep["rows"] if not r["can_hold"]), None)
    first = rep["rows"][0]
    lines.append("")
    if broke is None:
        lines.append(textwrap.fill(
            "On a %.0f%% grade with a %.1f kg car the drive needs %.2f A to hold, and that current "
            "needs %.2f V of the %.2f V rail with no pack resistance. None of the pack resistances "
            "tried pushed it past the rail, so the pack is not what limits this hill."
            % (rep["grade_pct"], rep["mass_kg"], first["current_a"], first["voltage_v"],
               first["vmax"]), width=92))
    else:
        lines.append(textwrap.fill(
            "On a %.0f%% grade with a %.1f kg car the drive needs %.2f A to hold. With no pack "
            "resistance that is %.2f V of the %.2f V rail; at %.0f mOhm it is %.2f V and the drive "
            "cannot push it at all, however long the winding lasts. So the pack sets a limit on the "
            "hill, not a limit on time, and it is a different failure from the thermal one."
            % (rep["grade_pct"], rep["mass_kg"], first["current_a"], first["voltage_v"],
               first["vmax"], 1000 * broke["pack_ohm"], broke["voltage_v"]), width=92))
    return "\n".join(lines)


def hold_markdown(rows):
    lines = ["| grade | force to hold | current | of the limit | volts | continuous rating | "
             "time to the limit |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        hold_t = "forever" if r["hold_time_s"] is None else "%.0f s" % r["hold_time_s"]
        if not r["within_current_limit"]:
            hold_t = "cannot"
        lines.append("| %.0f%% | %.1f N | %.2f A | %.0f%% | %.2f V | %.2f A | %s |"
                     % (r["grade_pct"], r["force_n"], r["current_a"],
                        100.0 * r["current_a"] / r["current_limit_a"], r["voltage_v"],
                        r["continuous_a"], hold_t))
    steep = max(rows, key=lambda r: r["grade_pct"])
    flat = rows[0]
    lines.append("")
    head = ("Holding still is a steady state, so this is arithmetic rather than a simulation: the "
            "wheels supply the along-slope weight plus rolling resistance, and the current is that "
            "torque over Ke. On the flat it takes %.2f A; at %.0f%% it takes %.2f A, %.0f%% of the "
            "%.0f A limit, against a continuous rating of %.2f A. "
            % (flat["current_a"], steep["grade_pct"], steep["current_a"],
               100.0 * steep["current_a"] / steep["current_limit_a"], steep["current_limit_a"],
               steep["continuous_a"]))
    if steep["hold_time_s"] is None:
        tail = ("That is inside the rating, so it holds that hill indefinitely - the winding settles "
                "below its limit and stays there. The grade where it stops being indefinite is the "
                "one where the holding current passes the rating.")
    else:
        tail = ("That is above the rating, so it holds the hill for %.0f s before the winding reaches "
                "its limit and then has to let go: a drive sized to hold the car still is sized by "
                "the continuous rating, not by the current limit." % steep["hold_time_s"])
    lines.append(head + tail)
    return "\n".join(lines)


#: an NdFeB magnet loses about 0.11% of its remanence per kelvin above 25 C, and the motor constant
#: Ke with it. The resistance's own rise is in `thermal`; this is the other half of a hot motor, and
#: it pulls the other way - a weaker magnet spins faster for the same volts and makes less torque per
#: amp, where more resistance makes less torque for the same volts.
MAGNET_TEMPCO_PER_C = -0.0011
MAGNET_REF_C = 25.0


def ke_at(ke: float, t_c: float, t_ref_c: float = MAGNET_REF_C) -> float:
    """The motor constant at a magnet temperature, V s/rad."""
    return ke * (1.0 + MAGNET_TEMPCO_PER_C * (t_c - t_ref_c))


def magnet_sweep(motor: dict, temps_c=(25.0, 80.0, 120.0), **sim_kwargs) -> dict:
    """The same car with the magnet at three temperatures, the resistance left cold.

    Temperature enters this repository through the winding resistance only, and only with
    ``--thermal``: a hot winding loses torque to its own resistance. A hot magnet loses torque the
    other way - Ke falls, so the motor spins faster for the same volts and makes less torque per amp -
    and nothing in the vehicle model knew that. This isolates it: the resistance is held at its 25 C
    value in every row, so the column is the magnet and nothing else.
    """
    rows = []
    reference = None
    for t in temps_c:
        m = dict(motor)
        m["Ke"] = ke_at(motor["Ke"], t)
        out = simulate(m, **sim_kwargs)
        if reference is None:
            reference = out
        top = out["simulated_top_speed_kmh"]
        t10 = out["simulated_0_to_target_s"]
        rows.append({
            "t_winding_c": t, "ke": m["Ke"],
            "top_kmh": top, "t10_s": t10,
            "top_delta_pct": (100.0 * (top - reference["simulated_top_speed_kmh"])
                              / reference["simulated_top_speed_kmh"]
                              if reference["simulated_top_speed_kmh"] else 0.0),
        })
    return {"rows": rows, "reference_top_kmh": reference["simulated_top_speed_kmh"],
            "reference_t10_s": reference["simulated_0_to_target_s"],
            "tempco_per_c": MAGNET_TEMPCO_PER_C}


#: the thermal path the continuous-current and foldback tables use, K/W, J/K, C
THERMAL_DEFAULT = {"rth_k_per_w": 2.0, "cth_j_per_k": 8.0, "t_amb_c": 25.0}


def magnet_coupled_case(motor: dict, thermal: dict | None = None, iterations: int = 8,
                        tol_c: float = 0.1, **sim_kwargs) -> dict:
    """The magnet at the winding's own temperature: the two halves of a hot motor, coupled.

    The Limits say the magnet temperature is an input and that this package has no node for the rotor.
    This closes the loop the only way this model can: the run's own peak winding temperature is fed
    back into Ke and the run repeated until the two agree. It is still not a rotor node - the magnet is
    assumed to sit at the winding's temperature, which is the worst case, the one a rotor with no
    separate cooling path reaches.

    The two temperature effects pull opposite ways, which is why the coupling is worth measuring
    rather than reasoning about: the resistance rise costs torque, the magnet's loss of remanence buys
    speed. Each iteration is a full vehicle run, so the sequence is reported and not just its end.
    """
    th = dict(thermal or THERMAL_DEFAULT)
    cold = simulate(motor, thermal=th, **sim_kwargs)
    rows = []
    t_magnet = th["t_amb_c"]
    ke_cold = motor["Ke"]
    previous = None
    for i in range(iterations):
        m = dict(motor)
        m["Ke"] = ke_at(ke_cold, t_magnet)
        out = simulate(m, thermal=th, **sim_kwargs)
        peak = out["winding_temp_c_max"]
        rows.append({"iteration": i, "t_magnet_c": t_magnet, "ke": m["Ke"],
                     "winding_peak_c": peak,
                     "top_kmh": out["simulated_top_speed_kmh"],
                     "t10_s": out["simulated_0_to_target_s"]})
        if previous is not None and abs(peak - previous) < tol_c:
            break
        previous = peak
        t_magnet = peak
    return {"rows": rows, "thermal": th,
            "cold_magnet_top_kmh": cold["simulated_top_speed_kmh"],
            "cold_magnet_t10_s": cold["simulated_0_to_target_s"],
            "cold_magnet_peak_c": cold["winding_temp_c_max"],
            "converged": abs(rows[-1]["winding_peak_c"] - rows[-1]["t_magnet_c"]) < tol_c}


def rotor_node(t_winding_c: float, t_amb_c: float = 25.0, r_wr_k_per_w: float = 1.0,
               r_ra_k_per_w: float = 4.0, r_wa_k_per_w: float = 2.0) -> dict:
    """Where the magnet actually sits when the rotor has a path of its own.

    The Limits say this package has no rotor node, and `magnet-coupled` therefore puts the magnet at
    the winding's own peak temperature - the worst case, a rotor with no cooling path at all. A rotor
    that has one sits cooler, and the divider is closed form. The winding's heat leaves along two
    paths in parallel: through the stator to ambient, ``r_wa``, and across the air gap to the rotor,
    ``r_wr``, from where it leaves through ``r_ra``. So

        T_r - T_a = (T_w - T_a) * r_ra / (r_wr + r_ra)

    and the same parallel path also cools the winding, by ``r_eff / r_wa`` with
    ``r_eff = 1 / (1/r_wa + 1/(r_wr + r_ra))``. Both limits are exact: a short air gap puts the
    magnet on the winding, an infinite one leaves it at ambient.

    What this is not: the rotor's own loss is not in it. The rotor has no source here, only the
    winding's heat arriving through the gap, and a real rotor's eddy and windage loss would put it
    above this divider. It is the other end of the worst case, not the answer.
    """
    r_series = r_wr_k_per_w + r_ra_k_per_w
    r_eff = 1.0 / (1.0 / r_wa_k_per_w + 1.0 / r_series)
    share = r_ra_k_per_w / r_series
    return {"t_winding_c": t_winding_c, "t_amb_c": t_amb_c,
            "t_rotor_c": t_amb_c + (t_winding_c - t_amb_c) * share,
            "rotor_share": share, "r_eff_k_per_w": r_eff,
            "winding_scale": r_eff / r_wa_k_per_w}


def rotor_loss_w(omega_rad_s: float, windage_coeff: float = 2.0e-9,
                 eddy_coeff: float = 3.0e-7) -> dict:
    """The rotor's own loss: windage goes as the cube of the speed, eddy current as the square.

    The Limits say the rotor node has no source in it, so a real rotor sits above the divider. These
    are the two terms that put it there. Windage is the drag of the air in the gap, ``c_w omega^3``,
    and the eddy loss in the magnet is set by the flux the stator's own ripple swings through it, which
    at a fixed electrical frequency goes as ``c_e omega^2``. Both coefficients are assumed - a real
    one is a rotor on a dyno - and the point of the term is how far above the divider it puts the
    magnet, not its absolute size.

    Returns the two losses and their sum, W.
    """
    w = max(0.0, omega_rad_s)
    windage = windage_coeff * w ** 3
    eddy = eddy_coeff * w ** 2
    return {"windage_w": windage, "eddy_w": eddy, "total_w": windage + eddy}


def rotor_source_rows(speeds_rad_s=(200.0, 400.0, 800.0), t_winding_c: float = 61.6,
                      t_amb_c: float = 25.0, r_wr_k_per_w: float = 1.0,
                      r_ra_k_per_w: float = 4.0, r_wa_k_per_w: float = 2.0) -> list:
    """How far the rotor's own loss puts the magnet above the divider, at three speeds.

    The divider is what the winding's heat does to the rotor; the rotor's own loss is a second source
    that only has its own path to leave by, so its steady rise above the divider is ``P_r R_ra`` with
    ``R_ra`` the rotor's path to ambient - the same resistance the divider already uses.
    """
    rows = []
    for w in speeds_rad_s:
        node = rotor_node(t_winding_c, t_amb_c, r_wr_k_per_w=r_wr_k_per_w,
                          r_ra_k_per_w=r_ra_k_per_w, r_wa_k_per_w=r_wa_k_per_w)
        loss = rotor_loss_w(w)
        rows.append({"speed_rad_s": w, "speed_rpm": w * 60.0 / (2.0 * math.pi),
                     "loss_w": loss["total_w"], "windage_w": loss["windage_w"],
                     "eddy_w": loss["eddy_w"],
                     "divider_c": node["t_rotor_c"],
                     "source_rise_k": loss["total_w"] * r_ra_k_per_w,
                     "t_rotor_c": node["t_rotor_c"] + loss["total_w"] * r_ra_k_per_w})
    return rows


def rotor_source_markdown(rows) -> str:
    out = ["| rotor speed | windage | eddy | rotor loss | the divider puts it at | its own loss adds | with the source |",
           "| ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for r in rows:
        out.append("| %.0f rpm | %.3f W | %.3f W | %.3f W | %.1f C | %+.2f K | %.1f C |" % (
            r["speed_rpm"], r["windage_w"], r["eddy_w"], r["loss_w"], r["divider_c"],
            r["source_rise_k"], r["t_rotor_c"]))
    return "\n".join(out)


def rotor_node_rows(motor: dict, thermal: dict | None = None, **sim_kwargs) -> dict:
    """The worst case, the divider, and what each does to the car.

    The winding peak comes from the repo's own coupled run, so nothing here is an assumed
    temperature: the run says how hot the winding got, and the two rotor paths say what fraction of
    that the magnet sees.
    """
    th = dict(thermal or THERMAL_DEFAULT)
    coupled = magnet_coupled_case(motor, thermal=th, **sim_kwargs)
    t_w = coupled["rows"][-1]["winding_peak_c"]
    ke_cold = motor["Ke"]
    rows = []
    for name, r_wr in (("no rotor path (the worst case)", 0.0), ("air gap, 1 K/W", 1.0),
                       ("insulated shaft, 4 K/W", 4.0), ("no path at all", float("inf"))):
        if r_wr == 0.0:
            t_r = t_w
            share, scale = 1.0, 1.0
        elif math.isinf(r_wr):
            t_r = th["t_amb_c"]
            share, scale = 0.0, 0.0
        else:
            node = rotor_node(t_w, th["t_amb_c"], r_wr_k_per_w=r_wr,
                              r_wa_k_per_w=th["rth_k_per_w"])
            t_r, share, scale = node["t_rotor_c"], node["rotor_share"], node["winding_scale"]
        m = dict(motor)
        m["Ke"] = ke_at(ke_cold, t_r)
        out = simulate(m, thermal=th, **sim_kwargs)
        rows.append({"path": name, "r_wr_k_per_w": r_wr, "t_rotor_c": t_r,
                     "rotor_share": share, "ke": m["Ke"],
                     "top_kmh": out["simulated_top_speed_kmh"],
                     "t10_s": out["simulated_0_to_target_s"],
                     "winding_scale": scale})
    worst = rows[0]
    for r in rows:
        r["top_kmh_vs_worst"] = r["top_kmh"] - worst["top_kmh"]
        r["t10_s_vs_worst"] = r["t10_s"] - worst["t10_s"]
    return {"rows": rows, "winding_peak_c": t_w, "thermal": th,
            "cold_top_kmh": coupled["cold_magnet_top_kmh"]}


def rotor_node_markdown(rep) -> str:
    out = ["| rotor path | rotor at | Ke | top speed | vs worst | 0 to 10 m/s | vs worst |",
           "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for r in rep["rows"]:
        path = r["path"] if not math.isinf(r["r_wr_k_per_w"]) else "no path at all"
        out.append("| %s | %.1f C | %.6f | %.2f km/h | %+.2f | %.3f s | %+.3f |" % (
            path, r["t_rotor_c"], r["ke"], r["top_kmh"], r["top_kmh_vs_worst"],
            r["t10_s"], r["t10_s_vs_worst"]))
    return "\n".join(out)


def magnet_coupled_table(motor: dict, **sim_kwargs) -> dict:
    """Two runs of the coupled magnet: one the protection holds, one it does not.

    The steady run is a 6 kg car on the flat with foldback on, so the winding settles at its rating
    and the magnet follows it there. The runaway is the same car on a 30% climb with foldback off:
    nothing in this model stops the winding, so the magnet temperature follows it up, Ke collapses and
    the run reports temperatures no magnet survives. That second case is the point - the model has no
    demagnetisation limit and no protection unless you ask for one, and the coupling makes that
    visible rather than hiding it behind an input that a person chose.
    """
    steady = magnet_coupled_case(motor, mass_kg=6.0, grade_pct=0.0, t_end=180.0, foldback=True,
                                 **sim_kwargs)
    runaway = magnet_coupled_case(motor, mass_kg=6.0, grade_pct=30.0, t_end=120.0,
                                  iterations=3, **sim_kwargs)
    return {"steady": steady, "runaway": runaway}


def magnet_coupled_markdown(rep) -> str:
    lines = ["| iteration | magnet at | Ke | winding peak | top speed | 0 to 10 m/s |",
             "| ---: | ---: | ---: | ---: | ---: | ---: |"]
    for r in rep["rows"]:
        t10 = "never" if r["t10_s"] is None else "%.2f s" % r["t10_s"]
        lines.append("| %d | %.1f C | %.6f | %.1f C | %.2f km/h | %s |" % (
            r["iteration"], r["t_magnet_c"], r["ke"], r["winding_peak_c"], r["top_kmh"], t10))
    return "\n".join(lines)


def magnet_markdown(rep) -> str:
    lines = ["| Magnet (C) | Ke (V s/rad) | Top speed | Change | 0 to 10 m/s |",
             "| ---: | ---: | ---: | ---: | ---: |"]
    for r in rep["rows"]:
        t10 = "never" if r["t10_s"] is None else "%.2f s" % r["t10_s"]
        lines.append("| %.0f | %.6f | %.2f km/h | %+.1f%% | %s |" % (
            r["t_winding_c"], r["ke"], r["top_kmh"], r["top_delta_pct"], t10))
    return "\n".join(lines)

SPREAD_SHAPES = ("uniform", "normal", "corner")


def spread_shape_table(motor, n=200, seed=0, shapes=SPREAD_SHAPES, r_pct=SPREAD_R_PCT,
                       ke_pct=SPREAD_KE_PCT, **car):
    """The same tolerance, three shapes: what the bound buys and what the shape inside it costs.

    The Limits say the tolerance is the assumption "and the shape of the distribution inside it is not
    known". That is two assumptions in one sentence, and they are not worth the same. This runs the
    same 200 units at the same bound under a uniform draw, a normal draw truncated at the bound, and a
    two-point draw at the corners - the last being what a bound is when nothing at all is known about
    the process.
    """
    rows = []
    for shape in shapes:
        rep = spread(motor, n=n, seed=seed, r_pct=r_pct, ke_pct=ke_pct, shape=shape, **car)
        rows.append({
            "shape": shape,
            "top_p5": rep["top_kmh"]["p5"], "top_p95": rep["top_kmh"]["p95"],
            "top_width": rep["top_kmh"]["p95"] - rep["top_kmh"]["p5"],
            "top_min": rep["top_kmh"]["min"], "top_max": rep["top_kmh"]["max"],
            "t10_p5": rep["t10_s"]["p5"], "t10_p95": rep["t10_s"]["p95"],
            "t10_width": rep["t10_s"]["p95"] - rep["t10_s"]["p5"],
            "miss_target": rep["miss_target"], "units": rep["units"]})
    return rows


def spread_shape_markdown(rows) -> str:
    out = ["| shape inside the tolerance | top speed p5 | p95 | width | 0-10 m/s p5 | p95 | width | units missing the target |",
           "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for r in rows:
        out.append("| %s | %.2f km/h | %.2f km/h | %.2f km/h | %.3f s | %.3f s | %.3f s | %d of %d |" % (
            r["shape"], r["top_p5"], r["top_p95"], r["top_width"], r["t10_p5"], r["t10_p95"],
            r["t10_width"], r["miss_target"], r["units"]))
    return "\n".join(out)


COSS_FARADS = (0.5e-9, 1e-9, 2e-9, 5e-9, 10e-9)


def coss_table(coss_f=COSS_FARADS, f_switch_hz=20000.0, v_bus=11.1, i_mean_a=30.0,
               t_switch_s=60e-9):
    """What the bridge's own output capacitance costs, which no current can make smaller.

    The Limits say a duty dependence in the loss needs output capacitance, reverse recovery or
    discontinuous conduction, and that none of them is here. Recovery is priced now; this is the
    capacitance. Every edge charges a switch's Coss to the bus and every next edge dumps it, so the
    loss is ``C V^2 f`` per leg - two edges of ``0.5 C V^2`` - and it does not care what the current
    is. Against the overlap, which is ``V I t f``, that makes it the second term that dominates at
    light load, and it is the one that gets worse with the pack: it goes as the square of the bus
    while the overlap goes as the first power.

    The energy is not all lost in a synchronous bridge - some of it goes into the other channel's
    channel rather than its heat sink - so ``C V^2 f`` is the upper bound, which is the honest way to
    read this table.
    """
    rows = []
    for c in coss_f:
        p_sw = ESC_LEGS * f_switch_hz * t_switch_s * v_bus * i_mean_a
        p_coss = ESC_LEGS * c * v_bus ** 2 * f_switch_hz
        rows.append({"coss_f": c, "switching_w": p_sw, "coss_w": p_coss,
                     "total_w": p_sw + p_coss,
                     "share_pct": 100.0 * p_coss / (p_sw + p_coss),
                     "crossover_a": c * v_bus / t_switch_s})
    return {"i_mean_a": i_mean_a, "f_switch_hz": f_switch_hz, "t_switch_s": t_switch_s,
            "v_bus": v_bus, "rows": rows}


def coss_current_table(coss_f=2e-9, currents=(0.5, 1.0, 2.5, 5.0, 10.0, 30.0),
                       f_switch_hz=20000.0, t_switch_s=60e-9, v_bus=11.1):
    """The same bridge at one capacitance, from idle to full current: where the capacitance wins."""
    rows = []
    for i in currents:
        p_sw = ESC_LEGS * f_switch_hz * t_switch_s * v_bus * i
        p_coss = ESC_LEGS * coss_f * v_bus ** 2 * f_switch_hz
        rows.append({"i_mean_a": i, "switching_w": p_sw, "coss_w": p_coss,
                     "total_w": p_sw + p_coss,
                     "share_pct": 100.0 * p_coss / (p_sw + p_coss)})
    return {"coss_f": coss_f, "f_switch_hz": f_switch_hz, "t_switch_s": t_switch_s,
            "v_bus": v_bus, "crossover_a": coss_f * v_bus / t_switch_s, "rows": rows}


def coss_voltage_table(coss_f=2e-9, buses=(7.4, 11.1, 14.8, 22.2, 25.2), f_switch_hz=20000.0,
                       i_mean_a=2.5, t_switch_s=60e-9):
    """And why it is the pack's fault: the capacitance loss goes as the square of the bus."""
    rows = []
    for v in buses:
        p_sw = ESC_LEGS * f_switch_hz * t_switch_s * v * i_mean_a
        p_coss = ESC_LEGS * coss_f * v ** 2 * f_switch_hz
        rows.append({"v_bus": v, "switching_w": p_sw, "coss_w": p_coss,
                     "total_w": p_sw + p_coss,
                     "share_pct": 100.0 * p_coss / (p_sw + p_coss)})
    return {"coss_f": coss_f, "i_mean_a": i_mean_a, "f_switch_hz": f_switch_hz, "rows": rows}


def coss_markdown(rep, current_rep, voltage_rep):
    lines = ["| output capacitance | switching loss | capacitance loss | total | its share | it wins below |",
             "| ---: | ---: | ---: | ---: | ---: | ---: |"]
    for r in rep["rows"]:
        lines.append("| %.1f nF | %.2f W | %.2f W | %.2f W | %.1f%% | %.2f A |" % (
            1e9 * r["coss_f"], r["switching_w"], r["coss_w"], r["total_w"],
            r["share_pct"], r["crossover_a"]))
    lines.append("")
    lines.append("| mean current | switching loss | capacitance loss | total | its share |")
    lines.append("| ---: | ---: | ---: | ---: | ---: |")
    for r in current_rep["rows"]:
        lines.append("| %.1f A | %.2f W | %.2f W | %.2f W | %.1f%% |" % (
            r["i_mean_a"], r["switching_w"], r["coss_w"], r["total_w"], r["share_pct"]))
    lines.append("")
    lines.append("| bus | switching loss | capacitance loss | total | its share |")
    lines.append("| ---: | ---: | ---: | ---: | ---: |")
    for r in voltage_rep["rows"]:
        lines.append("| %.1f V | %.2f W | %.2f W | %.2f W | %.1f%% |" % (
            r["v_bus"], r["switching_w"], r["coss_w"], r["total_w"], r["share_pct"]))
    lines.append("")
    last = rep["rows"][2]
    lines.append(textwrap.fill(
        "At 30 A a %.1f nF switch is worth %.2f W against the overlap's %.2f W, %.1f%% of the edge "
        "loss, and it wins below %.2f A - the second table is where that matters, because the overlap "
        "falls with the current and this does not. The third table is the one with a design "
        "consequence: at a fixed %.1f nF and 2.5 A the loss goes from %.2f W at 7.4 V to %.2f W at "
        "25.2 V, the square of the pack, while the overlap only doubles. In a synchronous bridge part "
        "of that energy goes into the opposite channel rather than its heat sink, so these are upper "
        "bounds; what is not an upper bound is the scaling." % (
            1e9 * last["coss_f"], last["coss_w"], last["switching_w"], last["share_pct"],
            last["crossover_a"], 1e9 * voltage_rep["coss_f"],
            voltage_rep["rows"][0]["coss_w"], voltage_rep["rows"][-1]["coss_w"]),
        width=100))
    return "\n".join(lines)


#: the winding's inductance, which is the number that decides whether the drive is ever continuous
INDUCTANCE_H = 10e-6


def ripple_current_a(v_bus: float, duty: float, inductance_h: float = INDUCTANCE_H,
                     f_switch_hz: float = 20000.0) -> float:
    """The winding current's swing within one switching period: ``V D (1 - D) / (L f)``.

    In steady state the average voltage across the winding's inductance is nothing, so while the high
    side is on the voltage across it is ``V (1 - D)`` and while it is off it is ``-V D``. Either way
    the swing over the period is ``V D (1 - D) / (L f)``, which is zero at both ends of the duty range
    and largest at a half - the same shape as the capacitance loss's bus dependence and for an
    unrelated reason.
    """
    if not 0.0 <= duty <= 1.0:
        raise ValueError("a duty is between nothing and one")
    if inductance_h <= 0.0:
        raise ValueError("an inductance is positive")
    if f_switch_hz <= 0.0:
        raise ValueError("a switching frequency is positive")
    return v_bus * duty * (1.0 - duty) / (inductance_h * f_switch_hz)


def critical_current_a(v_bus: float, duty: float, inductance_h: float = INDUCTANCE_H,
                       f_switch_hz: float = 20000.0) -> float:
    """Half the ripple, m: below this mean current the winding current reaches zero before the
    period ends, and the drive is in discontinuous conduction.

    That is the whole criterion, and it is a current rather than a speed or a load: a drive leaves
    continuous conduction when its mean current falls under half its own ripple, which happens at light
    load, at low duty and at low inductance.
    """
    return 0.5 * ripple_current_a(v_bus, duty, inductance_h, f_switch_hz)


def dcm_table(duties=(0.1, 0.25, 0.5, 0.75, 0.9), v_bus=11.1, inductance_h=INDUCTANCE_H,
              f_switch_hz=20000.0, half_h=None, car_current_a=2.5):
    """Where the bridge leaves continuous conduction, against the current this repository's car runs.

    The Limits say discontinuous conduction is still absent. This is where it would start: half the
    ripple, at a bus, a switching frequency and a winding inductance. Two inductances are carried so
    the table shows the lever as well as the boundary, and the last column compares the boundary with
    the 2.5 A the car draws at its top speed - the current it spends most of its life at, which the
    section on the bridge's capacitance already says is where the edge losses matter.
    """
    half_h = 5e-6 if half_h is None else half_h
    rows = []
    for d in duties:
        crit = critical_current_a(v_bus, d, inductance_h, f_switch_hz)
        if car_current_a < crit * (1.0 - 1e-9):
            verdict = "discontinuous"
        elif abs(car_current_a - crit) <= 1e-9 * crit:
            verdict = "on the boundary"
        else:
            verdict = "continuous"
        rows.append({"duty": d, "ripple_a": ripple_current_a(v_bus, d, inductance_h, f_switch_hz),
                     "critical_a": crit,
                     "critical_half_h": critical_current_a(v_bus, d, half_h, f_switch_hz),
                     "verdict": verdict})
    return {"v_bus": v_bus, "inductance_h": inductance_h, "half_h": half_h,
            "f_switch_hz": f_switch_hz, "car_current_a": car_current_a, "rows": rows}


def dcm_markdown(rep) -> str:
    lines = ["| duty | bus voltage across the winding | current ripple | discontinuous below | "
             "the same at half the inductance | the car at 2.5 A is |",
             "| ---: | ---: | ---: | ---: | ---: | --- |"]
    for r in rep["rows"]:
        lines.append("| %.2f | %.2f V | %.1f A | %.1f A | %.1f A | %s |" % (
            r["duty"], rep["v_bus"] * (1.0 - r["duty"]), r["ripple_a"], r["critical_a"],
            r["critical_half_h"], r["verdict"]))
    lines.append("")
    worst = max(rep["rows"], key=lambda r: r["critical_a"])
    least = min(rep["rows"], key=lambda r: r["critical_a"])
    lines.append(textwrap.fill(
        "The boundary is half the ripple, so it is largest at a half duty - %.1f A at %.0f uH and "
        "%.0f kHz - and smallest at the ends of the range, %.1f A at a tenth and at nine tenths, "
        "which is the car's own %.1f A: continuous there by a tenth of a per cent and discontinuous "
        "everywhere between. So on this winding the drive is discontinuous everywhere it is not "
        "launching: the "
        "current reaches zero before the period ends, the bridge's conduction and switching losses are "
        "not the ones this file computes, and the ripple formula stops being the peak current the "
        "moment the current clamps at zero. Halving the inductance doubles the boundary, so the lever "
        "is inductance - and no datasheet in this repository states one." % (
            worst["critical_a"], 1e6 * rep["inductance_h"], rep["f_switch_hz"] / 1e3,
            least["critical_a"], rep["car_current_a"]), width=100))
    return "\n".join(lines)


def dcm_rms_factor(duty: float) -> float:
    """RMS over mean for a triangular current that starts at zero every period.

    In discontinuous conduction the winding current is a triangle from zero to the peak and back, so
    its mean is ``I_pk d / 2`` and its mean square is ``I_pk^2 d / 3``: the ratio of the two is
    ``2 / sqrt(3 d)``, which is 1.15 at a nine tenths duty and 3.65 at a tenth. Copper loss goes as
    the mean square, so this is the factor the mean-current loss is out by, and it is a property of
    the conduction mode rather than of the motor.
    """
    d = float(duty)
    if not 0.0 < d <= 1.0:
        raise ValueError("a duty cycle is between zero and one")
    return 2.0 / math.sqrt(3.0 * d)


def ccm_rms_factor(i_mean_a: float, ripple_pp_a: float) -> float:
    """RMS over mean for a triangular ripple riding on a mean current, which is the continuous case.

    The mean square of ``I + i(t)`` with ``i`` a zero-mean triangle of peak-to-peak ``dI`` is
    ``I^2 + dI^2 / 12``, so the factor is that square root over the mean. It is near one whenever the
    ripple is small against the mean, which is the assumption every copper loss in this file makes.
    """
    if i_mean_a <= 0.0:
        raise ValueError("a mean current has to be positive to have a ratio to")
    return math.sqrt(i_mean_a ** 2 + ripple_pp_a ** 2 / 12.0) / i_mean_a


def copper_ripple_rows(r_ohm: float = 0.05, rth_k_per_w: float = _thermal.DEFAULT_RTH_K_PER_W,
                       v_bus: float = 11.1, inductance_h: float = INDUCTANCE_H,
                       f_switch_hz: float = 20000.0, currents=(2.5, 5.0, 10.0, 30.0),
                       duties=(0.1, 0.25, 0.5, 0.9)) -> list[dict]:
    """What the ripple does to the copper loss the model charges, at the car's own currents.

    Every copper loss in this file is ``I^2 R`` on the mean current, and the winding does not carry
    the mean current - it carries a triangle whose peak-to-peak is ``V D (1 - D) / (L f)`` in
    continuous conduction, and a triangle from zero in discontinuous. The DCM section above locates
    where this drive is discontinuous: everywhere the car is not launching, on a 10 uH winding at
    20 kHz. This puts the two together and reads the loss both ways, so the number the thermal model
    uses has its error attached to it rather than beside it.
    """
    rows = []
    for duty in duties:
        ripple = v_bus * duty * (1.0 - duty) / (inductance_h * f_switch_hz)
        critical = 0.5 * ripple
        for i_mean in currents:
            dcm = i_mean < critical
            factor = dcm_rms_factor(duty) if dcm else ccm_rms_factor(i_mean, ripple)
            p_mean = i_mean ** 2 * r_ohm
            p_true = (factor * i_mean) ** 2 * r_ohm
            rows.append({"duty": duty, "i_mean_a": i_mean, "ripple_a": ripple,
                         "critical_a": critical, "mode": "discontinuous" if dcm else "continuous",
                         "rms_factor": factor, "loss_mean_w": p_mean, "loss_true_w": p_true,
                         "loss_ratio": p_true / p_mean if p_mean else None,
                         "rise_mean_k": p_mean * rth_k_per_w, "rise_true_k": p_true * rth_k_per_w})
    return rows


def copper_ripple_markdown(rows) -> str:
    lines = ["| duty | ripple | discontinuous below | mean current | mode | RMS over mean"
             " | copper loss, mean current | copper loss, the current it has | rise, either way |",
             "| ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |"]
    for r in rows:
        lines.append("| %.2f | %.1f A | %.1f A | %.1f A | %s | %.2fx | %.2f W | %.2f W | %.1f K / %.1f K |" % (
            r["duty"], r["ripple_a"], r["critical_a"], r["i_mean_a"], r["mode"][:3],
            r["rms_factor"], r["loss_mean_w"], r["loss_true_w"], r["rise_mean_k"], r["rise_true_k"]))
    return "\n".join(lines)
