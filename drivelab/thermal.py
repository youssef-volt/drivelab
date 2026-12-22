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


#: a mount node beyond the case: the third link in the chain the Limits say is not there
DEFAULT_RTH_CM_K_PER_W = 0.0
DEFAULT_CTH_MOUNT_J_PER_K = 0.0


def three_node_advance(t_wind_c, t_case_c, t_mount_c, p_loss_w, dt_s, *,
                       rth_winding_to_case_k_per_w, rth_case_to_mount_k_per_w,
                       rth_mount_to_amb_k_per_w, cth_winding_j_per_k, cth_case_j_per_k,
                       cth_mount_j_per_k, t_amb_c):
    """Advance winding, case and mount by dt_s, the same explicit step the two-node model uses.

    Winding to case to mount to ambient, each with its own capacity. The step is subdivided against
    the fastest rate in the chain, so a tight coupling does not ring.
    """
    rate = (1.0 / (rth_winding_to_case_k_per_w * cth_winding_j_per_k)
            + 1.0 / (rth_winding_to_case_k_per_w * cth_case_j_per_k)
            + 1.0 / (rth_case_to_mount_k_per_w * cth_case_j_per_k)
            + 1.0 / (rth_case_to_mount_k_per_w * cth_mount_j_per_k)
            + 1.0 / (rth_mount_to_amb_k_per_w * cth_mount_j_per_k))
    n = max(1, min(20000, int(math.ceil(dt_s * rate / 0.2))))
    h = dt_s / n
    for _ in range(n):
        q_wc = (t_wind_c - t_case_c) / rth_winding_to_case_k_per_w
        q_cm = (t_case_c - t_mount_c) / rth_case_to_mount_k_per_w
        q_ma = (t_mount_c - t_amb_c) / rth_mount_to_amb_k_per_w
        t_wind_c += (p_loss_w - q_wc) / cth_winding_j_per_k * h
        t_case_c += (q_wc - q_cm) / cth_case_j_per_k * h
        t_mount_c += (q_cm - q_ma) / cth_mount_j_per_k * h
    return t_wind_c, t_case_c, t_mount_c


#: an NdFeB magnet's intrinsic coercivity at 20 C, and how fast it falls with temperature. Both are
#: grade averages rather than one datasheet, and the sweep below says which of them matters.
DEMAG_HCJ_20_KA_PER_M = 955.0
DEMAG_ALPHA_PER_K = -0.0055

#: the armature-reaction field at the magnet per amp of winding current, kA/m per amp. This is the
#: one number here that is geometry, and it is swept rather than asserted.
DEMAG_COUPLING_KA_PER_M_PER_A = 2.0


def coercivity_ka_per_m(t_c: float, hcj_20: float = DEMAG_HCJ_20_KA_PER_M,
                        alpha: float = DEMAG_ALPHA_PER_K) -> float:
    """An NdFeB magnet's intrinsic coercivity at a temperature, kA/m, floored at zero.

    A sintered NdFeB grade loses about half a percent of its coercivity per kelvin, so a magnet that
    is comfortable at 20 C is a different component at 150. Zero is the floor because there is no
    negative coercivity: at that temperature the material is gone, not weak.
    """
    if alpha >= 0.0:
        raise ValueError("coercivity falls with temperature")
    return max(0.0, hcj_20 * (1.0 + alpha * (t_c - 20.0)))


def zero_coercivity_c(hcj_20: float = DEMAG_HCJ_20_KA_PER_M,
                      alpha: float = DEMAG_ALPHA_PER_K) -> float:
    """The temperature at which that line reaches zero - where the magnet stops being a magnet."""
    return 20.0 - 1.0 / alpha


def demag_current_a(t_c: float, coupling_ka_per_m_per_a: float = DEMAG_COUPLING_KA_PER_M_PER_A,
                    **kw) -> float:
    """The winding current that would demagnetise the magnet at that temperature, A."""
    if coupling_ka_per_m_per_a <= 0.0:
        raise ValueError("a coupling is positive")
    return coercivity_ka_per_m(t_c, **kw) / coupling_ka_per_m_per_a


def demag_rows(temps_c=(20, 60, 100, 120, 150, 180, 200),
               couplings=(1.0, 2.0, 5.0)) -> list[dict]:
    """The demagnetising current against temperature, at three assumed couplings.

    The Limits say there is no demagnetisation limit, and that with the protection off the same
    iteration runs to 536 C. This is the limit that is missing: coercivity against temperature, and
    the current that would cross it, with the coupling swept because it is the geometry nobody here
    measured.
    """
    rows = []
    for t in temps_c:
        hc = coercivity_ka_per_m(t)
        row = {"t_c": t, "hcj_ka_per_m": hc}
        for c in couplings:
            row["limit_%g_a" % c] = hc / c if c > 0 else None
        rows.append(row)
    return rows


def demag_markdown(rows, couplings=(1.0, 2.0, 5.0)) -> str:
    head = "| magnet temperature | coercivity | limit at %.0f kA/m per A | limit at %.0f | limit at %.0f |"
    out = [head % (couplings[0], couplings[1], couplings[2]),
           "| ---: | ---: | ---: | ---: | ---: |"]
    for r in rows:
        out.append("| %.0f C | %.0f kA/m | %.0f A | %.0f A | %.0f A |" % (
            r["t_c"], r["hcj_ka_per_m"],
            r["limit_%g_a" % couplings[0]], r["limit_%g_a" % couplings[1]],
            r["limit_%g_a" % couplings[2]]))
    return "\n".join(out)


def chain_run(p_loss_w, config, t_end_s=1200.0, dt_s=0.05, t_amb_c=DEFAULT_T_AMB_C,
              t_max_c=DEFAULT_T_MAX_C):
    """Run a chain to steady state and report when the winding passes the limit, and where it settles.

    ``config`` is a dict of the three resistances and the three capacities. The time is the first
    time the winding reaches ``t_max_c``; the steady temperature is the winding's value at the end,
    which for a chain in series is set by the total resistance and not by the split.
    """
    t_w = t_c = t_m = t_amb_c
    t_limit = None
    t = 0.0
    while t < t_end_s:
        t_w, t_c, t_m = three_node_advance(
            t_w, t_c, t_m, p_loss_w, dt_s,
            rth_winding_to_case_k_per_w=config["rth_winding_to_case_k_per_w"],
            rth_case_to_mount_k_per_w=config["rth_case_to_mount_k_per_w"],
            rth_mount_to_amb_k_per_w=config["rth_mount_to_amb_k_per_w"],
            cth_winding_j_per_k=config["cth_winding_j_per_k"],
            cth_case_j_per_k=config["cth_case_j_per_k"],
            cth_mount_j_per_k=config["cth_mount_j_per_k"], t_amb_c=t_amb_c)
        t += dt_s
        if t_limit is None and t_w >= t_max_c:
            t_limit = t
    return {"t_limit_s": t_limit, "t_wind_c": t_w, "t_case_c": t_c, "t_mount_c": t_m,
            "rise_k": t_w - t_amb_c}


#: the three chains the sweep compares: the same total resistance and the same total capacity,
#: with the capacity in a different place each time
CHAIN_SPLITS = (
    ("winding", {"rth_winding_to_case_k_per_w": 0.5, "rth_case_to_mount_k_per_w": 0.5,
                 "rth_mount_to_amb_k_per_w": 1.0, "cth_winding_j_per_k": 46.0,
                 "cth_case_j_per_k": 1.0, "cth_mount_j_per_k": 1.0}),
    ("even", {"rth_winding_to_case_k_per_w": 0.5, "rth_case_to_mount_k_per_w": 0.5,
              "rth_mount_to_amb_k_per_w": 1.0, "cth_winding_j_per_k": 16.0,
              "cth_case_j_per_k": 16.0, "cth_mount_j_per_k": 16.0}),
    ("mount", {"rth_winding_to_case_k_per_w": 0.5, "rth_case_to_mount_k_per_w": 0.5,
               "rth_mount_to_amb_k_per_w": 1.0, "cth_winding_j_per_k": 2.0,
               "cth_case_j_per_k": 2.0, "cth_mount_j_per_k": 44.0}),
)


def chain_sweep(R_ohm, current_a, t_end_s=1200.0, dt_s=0.05):
    """Where the capacity sits, at a fixed total resistance and a fixed total capacity.

    The Limits say the thermal path is a chain this repository does not have: a winding-to-case split
    and a case capacity, both assumed, and no mount. This puts a mount in and asks the two questions
    the two-node model already answered for the case - does the extra node move *when* the limit
    arrives, and does it move *where* the winding settles.
    """
    p_loss = current_a * current_a * R_ohm
    rows = []
    for name, config in CHAIN_SPLITS:
        rep = chain_run(p_loss, config, t_end_s=t_end_s, dt_s=dt_s)
        total_rth = (config["rth_winding_to_case_k_per_w"] + config["rth_case_to_mount_k_per_w"]
                     + config["rth_mount_to_amb_k_per_w"])
        total_cth = (config["cth_winding_j_per_k"] + config["cth_case_j_per_k"]
                     + config["cth_mount_j_per_k"])
        rows.append({"split": name, "p_loss_w": p_loss, "total_rth_k_per_w": total_rth,
                     "total_cth_j_per_k": total_cth, **rep,
                     "predicted_rise_k": p_loss * total_rth})
    # the one-lump answer at the same total capacity and at this repository's default, from the
    # closed form rather than from the integrator: the chain is what the question is about
    lumps = []
    for label, cth in (("one lump, same capacity", 48.0),
                       ("one lump, default 8 J/K", DEFAULT_CTH_J_PER_K)):
        tau = DEFAULT_RTH_K_PER_W * cth
        steady = p_loss * DEFAULT_RTH_K_PER_W
        need = DEFAULT_T_MAX_C - DEFAULT_T_AMB_C
        lumps.append({"split": label, "total_rth_k_per_w": DEFAULT_RTH_K_PER_W,
                      "total_cth_j_per_k": cth, "p_loss_w": p_loss,
                      "t_limit_s": (-tau * math.log(1.0 - need / steady)) if steady > need else None,
                      "t_wind_c": DEFAULT_T_AMB_C + steady, "rise_k": steady,
                      "predicted_rise_k": steady})
    return {"rows": rows, "lumps": lumps}


def chain_markdown(rep) -> str:
    out = ["| capacity in | total R (K/W) | total C (J/K) | loss | time to 120 C | winding settles | predicted rise |",
           "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for r in [*rep["rows"], *rep["lumps"]]:
        out.append("| %s | %.1f | %.1f | %.1f W | %s | %.1f C | %.1f K |" % (
            r["split"], r["total_rth_k_per_w"], r["total_cth_j_per_k"], r["p_loss_w"],
            "-" if r["t_limit_s"] is None else "%.1f s" % r["t_limit_s"],
            r["t_wind_c"], r["predicted_rise_k"]))
    return "\n".join(out)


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
