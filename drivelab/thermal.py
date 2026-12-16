"""The thermal limit: how much current a winding can carry for how long.

The fit gives a winding resistance for every motor, and the resistance is what heats the
winding. That is enough to say something the rest of the tool cannot: the current a motor can
hold continuously, and the duty cycle it can take at a higher peak.

The model is the standard first-order lump:

    P  = I^2 R
    dT/dt = (P - (T - T_amb) / R_th) / C_th

so at steady state T - T_amb = I^2 R R_th, and the continuous current is

    I_cont = sqrt((T_max - T_amb) / (R * R_th))

R_th and C_th are not in the bench data and are not measured here. They are assumptions you
supply, and the README says so: the resistance is measured, the thermal path is not. Copper
also rises about 0.4% per degree, so a hot winding has more resistance than the fit used,
which makes these numbers slightly optimistic rather than conservative.
"""
import math

#: a typical small outrunner bolted to a plate: kelvin per watt, and joules per kelvin
DEFAULT_RTH_K_PER_W = 2.0
DEFAULT_CTH_J_PER_K = 8.0
DEFAULT_T_MAX_C = 120.0
DEFAULT_T_AMB_C = 25.0
COPPER_TEMPCO_PER_C = 0.00393

#: the second node, off by default: winding to case, and the case's own heat capacity.
#: Zero on either one keeps the single lump, which is what every committed number uses.
DEFAULT_RTH_WC_K_PER_W = 0.0
DEFAULT_CTH_CASE_J_PER_K = 0.0


def resistance_at(R_cold_ohm, t_c, t_ref_c=25.0):
    """Copper resistance at a winding temperature, for the honesty check on the model."""
    return R_cold_ohm * (1.0 + COPPER_TEMPCO_PER_C * (t_c - t_ref_c))


def continuous_current(R_ohm, rth_k_per_w=DEFAULT_RTH_K_PER_W, t_amb_c=DEFAULT_T_AMB_C,
                      t_max_c=DEFAULT_T_MAX_C, hot=False):
    """Current the winding can hold forever without passing t_max_c.

    With hot=True the resistance is evaluated at t_max_c instead of at ambient, which is the
    self-consistent answer: the winding that reaches the limit has the resistance it has at
    that temperature.
    """
    if t_max_c <= t_amb_c:
        return 0.0
    R = resistance_at(R_ohm, t_max_c) if hot else R_ohm
    return math.sqrt((t_max_c - t_amb_c) / (R * rth_k_per_w))


def duty_cycle(i_peak_a, i_cont_a):
    """Fraction of the time a peak current may be applied for the same average heating."""
    if i_peak_a <= 0:
        return 1.0
    if i_peak_a <= i_cont_a:
        return 1.0
    return (i_cont_a / i_peak_a) ** 2


def temperature_rise(i_a, R_ohm, rth_k_per_w=DEFAULT_RTH_K_PER_W, cth_j_per_k=DEFAULT_CTH_J_PER_K,
                     t_s=0.0):
    """Winding temperature rise above ambient after t_s seconds of constant current."""
    tau = rth_k_per_w * cth_j_per_k
    steady = i_a * i_a * R_ohm * rth_k_per_w
    if t_s <= 0:
        return 0.0
    return steady * (1.0 - math.exp(-t_s / tau))


def thermal_time_constant(rth_k_per_w=DEFAULT_RTH_K_PER_W, cth_j_per_k=DEFAULT_CTH_J_PER_K):
    return rth_k_per_w * cth_j_per_k


def path_resistance_k_per_w(rth_case_to_amb_k_per_w=DEFAULT_RTH_K_PER_W,
                            rth_winding_to_case_k_per_w=DEFAULT_RTH_WC_K_PER_W):
    """Winding to ambient through the whole path.

    At steady state both nodes carry the same heat, so the temperature rise the winding settles
    at depends on the sum of the two resistances, not on how it is split between them.
    """
    return rth_case_to_amb_k_per_w + rth_winding_to_case_k_per_w


def two_node_advance(t_wind_c, t_case_c, p_loss_w, dt_s, *, rth_case_to_amb_k_per_w,
                     cth_winding_j_per_k, rth_winding_to_case_k_per_w, cth_case_j_per_k,
                     t_amb_c):
    """Advance a winding and a case by dt_s with the same explicit step the single lump uses.

    The winding heats on its own small capacity and loses heat to the case, the case loses it to
    ambient on the larger one. The step is subdivided when the winding-to-case coupling is fast
    against dt_s, so a pair with a small coupling resistance does not ring.
    """
    rate = (1.0 / (rth_winding_to_case_k_per_w * cth_winding_j_per_k)
            + 1.0 / (rth_winding_to_case_k_per_w * cth_case_j_per_k)
            + 1.0 / (rth_case_to_amb_k_per_w * cth_case_j_per_k))
    n = max(1, min(1000, int(math.ceil(dt_s * rate / 0.2))))
    h = dt_s / n
    for _ in range(n):
        q = (t_wind_c - t_case_c) / rth_winding_to_case_k_per_w
        t_wind_c += (p_loss_w - q) / cth_winding_j_per_k * h
        t_case_c += (q - (t_case_c - t_amb_c) / rth_case_to_amb_k_per_w) / cth_case_j_per_k * h
    return t_wind_c, t_case_c


def table(rows, rth_k_per_w=DEFAULT_RTH_K_PER_W, t_amb_c=DEFAULT_T_AMB_C,
          t_max_c=DEFAULT_T_MAX_C, top=8, peak_a=None):
    """Continuous current for the best-fitting motors, with the duty cycle for a given peak."""
    out = []
    for r in rows[:top]:
        R = r["R_mohm"] / 1000.0
        cold = continuous_current(R, rth_k_per_w, t_amb_c, t_max_c)
        hot = continuous_current(R, rth_k_per_w, t_amb_c, t_max_c, hot=True)
        row = {
            "motor": r["motor"], "kv_label": r["kv_label"], "R_mohm": r["R_mohm"],
            "fit_err_pct": r["err_speed_pct"],
            "i_cont_cold_a": cold, "i_cont_hot_a": hot,
        }
        if peak_a:
            # the duty that holds is the one against the hot rating: the winding that reaches the
            # limit is at the resistance the hot column was computed from, so the cold duty is an
            # upper bound and not the answer
            row["duty_at_peak"] = duty_cycle(peak_a, hot)
            row["duty_at_peak_cold"] = duty_cycle(peak_a, cold)
        out.append(row)
    return out


def to_markdown(rows, rth_k_per_w, t_amb_c, t_max_c, peak_a=None):
    head = ("| motor | R (mOhm) | fit error | continuous, cold R | continuous, hot R |"
            + (" duty at %g A, hot R | duty at %g A, cold R |" % (peak_a, peak_a) if peak_a else ""))
    sep = "| --- | --- | --- | --- | --- |" + (" --- | --- |" if peak_a else "")
    lines = ["Winding %d to %d C, thermal resistance %.1f K/W (assumed), resistance measured."
             % (t_amb_c, t_max_c, rth_k_per_w), "", head, sep]
    for r in rows:
        line = "| %s | %.1f | %.1f%% | %.1f A | %.1f A |" % (
            r["motor"], r["R_mohm"], r["fit_err_pct"], r["i_cont_cold_a"], r["i_cont_hot_a"])
        if peak_a:
            line += " %.0f%% | %.0f%% |" % (100.0 * r["duty_at_peak"],
                                            100.0 * r["duty_at_peak_cold"])
        lines.append(line)
    return "\n".join(lines)
