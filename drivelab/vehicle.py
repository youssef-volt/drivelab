"""Simulated vehicle performance from a fitted motor model.

This is a simulation with stated assumptions. It is NOT validated against a real
vehicle, and nothing here should be reported as a measured result.
"""
import math

G = 9.81
RHO_AIR = 1.225


def simulate(motor, *, battery_v, gear_ratio, wheel_radius_m, mass_kg,
             current_limit_a, crr=0.02, cd=0.9, area_m2=0.05,
             drivetrain_eff=0.9, traction_mu=0.9, t_end=60.0, dt=0.001,
             target_speed_mps=20.0):
    """Integrate a point-mass vehicle. Returns a dict of simulated results and a trace."""
    Ke, R = motor["Ke"], motor["R_ohm"]
    v = 0.0
    t = 0.0
    t_target = None
    trace = []
    while t < t_end:
        w_motor = v / wheel_radius_m * gear_ratio
        i_avail = (battery_v - Ke * w_motor) / R if R > 0 else 0.0
        i = max(0.0, min(current_limit_a, i_avail))
        torque = Ke * i
        f_drive = torque * gear_ratio * drivetrain_eff / wheel_radius_m
        f_traction = traction_mu * mass_kg * G
        traction_limited = f_drive > f_traction
        f_drive = min(f_drive, f_traction)
        f_roll = crr * mass_kg * G
        f_drag = 0.5 * RHO_AIR * cd * area_m2 * v * v
        a = (f_drive - f_roll - f_drag) / mass_kg
        if a <= 0 and v > 0:
            break
        v = max(0.0, v + a * dt)
        t += dt
        if t_target is None and v >= target_speed_mps:
            t_target = t
        if abs(t * 1000 % 100) < 1e-6:
            trace.append({"t": round(t, 3), "v": round(v, 3), "a": round(a, 3), "i": round(i, 2)})
    w_motor = v / wheel_radius_m * gear_ratio
    i_top = max(0.0, min(current_limit_a, (battery_v - Ke * w_motor) / R))
    return {
        "simulated_top_speed_mps": v,
        "simulated_top_speed_kmh": v * 3.6,
        "simulated_0_to_target_s": t_target,
        "target_speed_mps": target_speed_mps,
        "current_at_top_speed_a": i_top,
        "traction_limited_at_start": traction_limited,
        "trace": trace,
        "assumptions": {
            "battery_v": battery_v, "gear_ratio": gear_ratio,
            "wheel_radius_m": wheel_radius_m, "mass_kg": mass_kg,
            "current_limit_a": current_limit_a, "crr": crr, "cd": cd,
            "area_m2": area_m2, "drivetrain_eff": drivetrain_eff,
            "traction_mu": traction_mu,
        },
        "note": "simulation only; not validated against a real vehicle",
    }
