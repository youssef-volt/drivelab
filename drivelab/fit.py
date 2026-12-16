"""Fit a lumped DC/BLDC motor model to measured bench rows.

Model, per bench row, with the ESC duty d = throttle/100:

    V_batt * d = R * I + Ke * w + V0        (V0 optional, a fixed ESC/wiring drop)

w in rad/s, Ke in V*s/rad, R in ohm. Ke is also the torque constant Kt in N*m/A
for an ideal machine, so the fit gives both the electrical and the mechanical side.

Identifiability note: inside one prop at one voltage, I and w are almost
proportional, so R and Ke cannot be separated. They are separated by pooling
rows across props and battery voltages for the same motor and KV, which is what
this module does.
"""
import math
import numpy as np


def _design(rows, with_offset):
    A = [[r["current_a"], r["rpm"] * 2 * math.pi / 60.0] for r in rows]
    if with_offset:
        A = [row + [1.0] for row in A]
    b = [r["voltage_v"] * r["throttle"] / 100.0 for r in rows]
    return np.array(A, dtype=float), np.array(b, dtype=float)


def fit_model(rows, with_offset=False, robust=True, iterations=6, huber_k=1.5):
    """Least squares fit, optionally robust (Huber IRLS) so single bad bench rows cannot drag it."""
    A, b = _design(rows, with_offset)
    w = np.ones(len(b))
    sol = None
    for _ in range(iterations if robust else 1):
        Aw = A * w[:, None]
        bw = b * w
        sol, *_ = np.linalg.lstsq(Aw, bw, rcond=None)
        if not robust:
            break
        resid = A @ sol - b
        scale = np.median(np.abs(resid)) or 1e-9
        w = np.minimum(1.0, huber_k * scale / np.maximum(np.abs(resid), 1e-12))
    R, Ke = float(sol[0]), float(sol[1])
    V0 = float(sol[2]) if with_offset else 0.0
    return {"R_ohm": R, "Ke": Ke, "V0_v": V0,
            "kv_fit_rpm_per_v": 60.0 / (2 * math.pi * Ke) if Ke else float("nan")}


def conditioning(rows):
    """How well these rows can separate R from Ke at all.

    The two regressors are the measured current and the speed. Inside one prop at one voltage they
    rise together with throttle, so they are nearly proportional and the fit's split between
    resistance and back-EMF constant is decided by the small part of the spread that is not
    proportional: a second prop, a second battery voltage, or the offset term. That is measurable
    before any fit is attempted, and it is worth reporting next to the error, because a badly
    conditioned group's R and Ke mean very little even when its speed prediction is good.

    ``corr_i_w`` is the correlation of the two regressors over the pooled rows, ``cond_2x2`` the
    condition number of the design matrix with each column scaled to unit norm (1.0 would be
    perfectly orthogonal, large is collinear).
    """
    i = np.array([r["current_a"] for r in rows], dtype=float)
    w = np.array([r["rpm"] * 2 * math.pi / 60.0 for r in rows], dtype=float)
    out = {"n_props": len({r["prop"] for r in rows}),
           "n_voltages": len({round(r["voltage_v"], 3) for r in rows}),
           "v_min": min(r["voltage_v"] for r in rows),
           "v_max": max(r["voltage_v"] for r in rows),
           "corr_i_w": None, "cond_2x2": None}
    if len(rows) > 2 and i.std() > 0 and w.std() > 0:
        out["corr_i_w"] = float(np.corrcoef(i, w)[0, 1])
        A = np.column_stack([i, w])
        norms = np.linalg.norm(A, axis=0)
        if np.all(norms > 0):
            out["cond_2x2"] = float(np.linalg.cond(A / norms))
    return out


def physically_valid(model, r_min=1e-4, r_max=5.0):
    """Reject only non-physical fits.

    A disagreement between the fitted Kv and the labelled Kv is NOT grounds for exclusion:
    the label comes from marketing copy and the bench row is the measurement. Mismatches are
    reported as a finding instead, so a good fit is never thrown away for disagreeing with a label.
    """
    if not (r_min < model["R_ohm"] < r_max):
        return False, "resistance out of range"
    if not (model["Ke"] > 0):
        return False, "non-positive Ke"
    return True, "ok"


def parameter_errors(rows, model):
    """One-sigma standard errors of R and Ke from the fit's own residual, in the fit's units.

    The fit is linear in (R, Ke, V0), so the covariance is the textbook sigma^2 (A^T A)^-1 with
    sigma^2 estimated from the residual degrees of freedom. That is the honest scale for "how well do
    these rows pin the parameters down", and it is what the vehicle sensitivity runs use: a motor
    whose rows barely constrain Ke should not have its simulated top speed quoted to three digits.
    """
    A, b = _design(rows, bool(model.get("V0_v")))
    sol = np.array([model["R_ohm"], model["Ke"]]
                   + ([model["V0_v"]] if model.get("V0_v") else []), dtype=float)
    resid = A @ sol - b
    dof = max(1, len(b) - A.shape[1])
    sigma2 = float(resid @ resid) / dof
    try:
        cov = sigma2 * np.linalg.inv(A.T @ A)
    except np.linalg.LinAlgError:
        return {"R_se": None, "Ke_se": None, "V0_se": None, "resid_sigma_v": math.sqrt(sigma2),
                "dof": dof, "note": "design matrix is singular"}
    out = {"R_se": float(math.sqrt(max(cov[0, 0], 0.0))),
           "Ke_se": float(math.sqrt(max(cov[1, 1], 0.0))),
           "V0_se": float(math.sqrt(max(cov[2, 2], 0.0))) if A.shape[1] > 2 else None,
           "resid_sigma_v": math.sqrt(sigma2), "dof": dof}
    out["R_rel_se"] = out["R_se"] / model["R_ohm"] if model["R_ohm"] else None
    out["Ke_rel_se"] = out["Ke_se"] / model["Ke"] if model["Ke"] else None
    return out


def predict(model, row):
    """Predict speed from current and current from speed at this row's operating point."""
    w = row["rpm"] * 2 * math.pi / 60.0
    v_eff = row["voltage_v"] * row["throttle"] / 100.0 - model["V0_v"]
    w_hat = (v_eff - model["R_ohm"] * row["current_a"]) / model["Ke"]
    i_hat = (v_eff - model["Ke"] * w) / model["R_ohm"]
    return w_hat, i_hat


def score(model, rows, min_current_a=0.3, pct_current_floor_a=1.0):
    """Median absolute percentage error on speed, plus current error in amps and in percent.

    Current is scored in amps across all rows, and in percent only above 1 A where the
    percentage is meaningful. Below that the resistance term dominates and a small
    absolute error becomes a huge percentage.
    """
    ew, ei_abs, ei_pct = [], [], []
    for r in rows:
        w = r["rpm"] * 2 * math.pi / 60.0
        w_hat, i_hat = predict(model, r)
        if w > 0:
            ew.append(abs(w_hat - w) / w * 100.0)
        if r["current_a"] >= min_current_a:
            ei_abs.append(abs(i_hat - r["current_a"]))
        if r["current_a"] >= pct_current_floor_a:
            ei_pct.append(abs(i_hat - r["current_a"]) / r["current_a"] * 100.0)
    return {
        "err_speed_pct": float(np.median(ew)) if ew else None,
        "err_current_abs_a": float(np.median(ei_abs)) if ei_abs else None,
        "err_current_pct": float(np.median(ei_pct)) if ei_pct else None,
        "n": len(rows),
    }


def in_training_range(train, row):
    """Is this test row inside the current and speed range the model was fitted on?

    A held-out propeller can still be interpolation (its rows sit inside the fitted range) or
    extrapolation (outside it). The two are different questions and the report separates them.
    """
    ti = [r["current_a"] for r in train]
    tw = [r["rpm"] for r in train]
    return (min(ti) <= row["current_a"] <= max(ti)) and (min(tw) <= row["rpm"] <= max(tw))


def residuals(model, rows):
    """How far the measured rows sit off the model's plane, in volts.

    The model says V_batt * duty = R I + Ke w + V0. For a group of bench rows that really is one
    motor at one temperature, the left side minus the right side is a straight-line residual: it
    should be millivolts and structureless. A group whose rows scatter off that plane cannot be
    fitted better by any choice of R and Ke, and this number says so before any error percentage
    does.
    """
    res = []
    for r in rows:
        v_eff = r["voltage_v"] * r["throttle"] / 100.0
        w = r["rpm"] * 2 * math.pi / 60.0
        res.append(v_eff - (model["R_ohm"] * r["current_a"] + model["Ke"] * w + model["V0_v"]))
    if not res:
        return {"n": 0, "rms_v": None, "max_abs_v": None, "corr_with_current": None}
    arr = np.array(res, dtype=float)
    cur = np.array([r["current_a"] for r in rows], dtype=float)
    corr = None
    if len(arr) > 2 and arr.std() > 1e-12 and cur.std() > 1e-12:
        corr = float(np.corrcoef(arr, cur)[0, 1])
    return {"n": len(arr), "rms_v": float(np.sqrt(np.mean(arr ** 2))),
            "max_abs_v": float(np.max(np.abs(arr))), "corr_with_current": corr}


def score_split(model, train, test):
    """Held-out speed error, separated into rows inside the fitted range and rows outside it."""
    inside, outside = [], []
    for r in test:
        w = r["rpm"] * 2 * math.pi / 60.0
        if w <= 0:
            continue
        w_hat, _ = predict(model, r)
        err = abs(w_hat - w) / w * 100.0
        (inside if in_training_range(train, r) else outside).append(err)
    return {
        "err_inside_pct": float(np.median(inside)) if inside else None,
        "err_outside_pct": float(np.median(outside)) if outside else None,
        "n_inside": len(inside),
        "n_outside": len(outside),
        "inside_errors": inside,
        "outside_errors": outside,
    }


def split_by_prop(rows, hold_prop):
    """Train on every prop but one, test on the held-out prop. Never splits within a prop."""
    train = [r for r in rows if r["prop"] != hold_prop]
    test = [r for r in rows if r["prop"] == hold_prop]
    return train, test

def implied_ke_by_prop(rows, model):
    """The back-EMF constant each propeller's rows imply on their own.

    For one row the voltage equation gives Ke = (V_batt*duty - R*I) / w, with R taken from the fit.
    A group of rows that really are one motor at one temperature gives the same Ke from every
    propeller; a spread means the rows disagree about the machine they were measured on, and no
    single R and Ke can satisfy all of them.
    """
    by_prop = {}
    for r in rows:
        w = r["rpm"] * 2 * math.pi / 60.0
        if w <= 0:
            continue
        v = r["voltage_v"] * r["throttle"] / 100.0
        by_prop.setdefault(r["prop"], []).append((v - model["R_ohm"] * r["current_a"]) / w)
    return {p: float(np.median(v)) for p, v in by_prop.items() if v}


def ke_spread(rows, model):
    """How far apart the propellers' implied Ke values are, as a ratio of the largest to the smallest.

    None when fewer than two propellers survive, because one propeller cannot disagree with itself.
    """
    ks = implied_ke_by_prop(rows, model)
    if len(ks) < 2:
        return None
    vals = [v for v in ks.values() if v > 0]
    if len(vals) < 2:
        return None
    return float(max(vals) / min(vals))
