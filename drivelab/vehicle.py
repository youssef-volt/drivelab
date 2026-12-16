"""Simulated vehicle performance from a fitted motor model.

This is a simulation with stated assumptions. It is NOT validated against a real
vehicle, and nothing here should be reported as a measured result.
"""
import math

from . import thermal as _thermal

G = 9.81
RHO_AIR = 1.225


def simulate(motor, *, battery_v, gear_ratio, wheel_radius_m, mass_kg,
             current_limit_a, crr=0.02, cd=0.9, area_m2=0.05,
             drivetrain_eff=0.9, traction_mu=0.9, t_end=60.0, dt=0.001,
             target_speed_mps=20.0, grade_pct=0.0, thermal=None, foldback=False,
             foldback_tau_s=0.0, foldback_release_k=0.0, pack_resistance_ohm=0.0):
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

    ``foldback_tau_s`` gives that protection a finite response: the current ceiling moves toward the
    continuous rating with that time constant instead of jumping to it, so the winding overshoots
    ``t_max_c`` for a while, the way a real drive's current limit ramps. ``foldback_release_k`` keeps
    it folded back until the winding has cooled that many kelvin below the limit, instead of releasing
    the moment it dips under it. Both default to zero, which is the instantaneous clamp.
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
    v = 0.0
    v_peak = 0.0
    t = 0.0
    R = R_cold
    t_wind_max = t_wind if th else None
    t_case_max = t_case
    t_target = None
    trace = []
    step = 0
    while t < t_end:
        w_motor = v / wheel_radius_m * gear_ratio
        R = _thermal.resistance_at(R_cold, t_wind) if th else R_cold
        r_total = R + pack_resistance_ohm
        i_avail = (battery_v - Ke * w_motor) / r_total if r_total > 0 else 0.0
        i = max(0.0, min(current_limit_a, i_avail))
        if foldback and i_cont is not None:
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
        f_drive = min(f_drive, f_traction)
        f_roll = crr * mass_kg * G
        f_grade = mass_kg * G * math.sin(math.atan(grade_pct / 100.0))
        f_drag = 0.5 * RHO_AIR * cd * area_m2 * v * v
        a = (f_drive - f_roll - f_grade - f_drag) / mass_kg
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
    i_top = max(0.0, min(current_limit_a, (battery_v - Ke * w_motor) / (R + pack_resistance_ohm)))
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
        "traction_limited_at_start": traction_limited,
        "trace": trace,
        "assumptions": {
            "battery_v": battery_v, "pack_resistance_ohm": pack_resistance_ohm,
            "gear_ratio": gear_ratio,
            "wheel_radius_m": wheel_radius_m, "mass_kg": mass_kg,
            "current_limit_a": current_limit_a, "crr": crr, "cd": cd,
            "area_m2": area_m2, "drivetrain_eff": drivetrain_eff,
            "traction_mu": traction_mu, "grade_pct": grade_pct,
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
