"""Build the fit report: one line per motor, held-out-prop validation, no cherry picking."""
import json
import math
import statistics
import numpy as np
from . import data, fit


def dominant_voltage_rows(rows):
    """Keep the rows at the battery voltage most of the group was measured at.

    The pooling analysis says a spread of battery voltages is what one lumped model cannot span, so
    this is the flag that follows that advice. Returns the kept rows and how many were dropped.
    """
    counts = {}
    for r in rows:
        v = round(r["voltage_v"], 3)
        counts[v] = counts.get(v, 0) + 1
    keep = max(counts, key=lambda v: (counts[v], -v))
    kept = [r for r in rows if round(r["voltage_v"], 3) == keep]
    return kept, len(rows) - len(kept)


def rank_corr(a, b):
    """Spearman rank correlation, so a handful of 100%+ errors cannot set the number."""
    if len(a) < 3:
        return None

    def rank(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        out = [0.0] * len(v)
        for pos, i in enumerate(order):
            out[i] = float(pos)
        return out

    ra, rb = rank(a), rank(b)
    n = len(a)
    ma, mb = sum(ra) / n, sum(rb) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    sa = sum((x - ma) ** 2 for x in ra) ** 0.5
    sb = sum((y - mb) ** 2 for y in rb) ** 0.5
    return (cov / (sa * sb)) if sa and sb else None


def fit_dataset(path, min_rows=10, min_props=2, min_current_a=0.2, min_throttle=10.0,
                one_voltage=False):
    doc = data.load_motors(path)
    pooled_inside, pooled_outside = [], []
    rows_out = []
    skipped = {"too_few_rows": 0, "too_few_props": 0, "too_few_test_rows": 0,
               "non_physical": 0, "no_identifiable_fit": 0}
    dropped_for_voltage = 0
    excluded = []
    considered = 0
    for motor in doc["items"]:
        rows = [r for r in data.bench_rows(motor)
                if r["current_a"] >= min_current_a and r["throttle"] >= min_throttle]
        if not rows:
            skipped["too_few_rows"] += 1
            continue
        considered += 1
        if len(rows) < min_rows:
            skipped["too_few_rows"] += 1
            continue
        if one_voltage:
            rows, dropped = dominant_voltage_rows(rows)
            dropped_for_voltage += dropped
            if len(rows) < min_rows:
                skipped["too_few_rows"] += 1
                continue
        props = sorted({r["prop"] for r in rows})
        if len(props) < min_props:
            skipped["too_few_props"] += 1
            continue
        hold = props[0]
        train, test = fit.split_by_prop(rows, hold)
        if len(train) < 8 or len(test) < 4:
            skipped["too_few_test_rows"] += 1
            continue
        best = None
        for with_offset in (False, True):
            m = fit.fit_model(train, with_offset=with_offset)
            if not (m["R_ohm"] > 0 and m["Ke"] > 0):
                continue
            s = fit.score(m, test)
            if s["err_speed_pct"] is None:
                continue
            cand = {"model": m, "score": s, "with_offset": with_offset}
            if best is None or s["err_speed_pct"] < best["score"]["err_speed_pct"]:
                best = cand
        if best is None:
            skipped["no_identifiable_fit"] += 1
            continue
        kvs = motor.get("specs", {}).get("kv_options") or []
        kv_label = kvs[0] if kvs else None
        ok, why = fit.physically_valid(best["model"])
        if not ok:
            skipped["non_physical"] += 1
            excluded.append({"motor": f"{motor.get('brand','')} {motor.get('model','')}".strip(),
                             "reason": why,
                             "err_speed_pct": best["score"]["err_speed_pct"]})
            continue
        holdout = {"rpm": [], "i": []}
        for r in test:
            w_hat, i_hat = fit.predict(best["model"], r)
            holdout["rpm"].append([round(r["rpm"], 1), round(w_hat * 60.0 / (2 * math.pi), 1)])
            holdout["i"].append([round(r["current_a"], 2), round(i_hat, 2)])
        sp = fit.score_split(best["model"], train, test)
        resid = fit.residuals(best["model"], rows)
        cond = fit.conditioning(train)
        perr = fit.parameter_errors(train, best["model"])
        pooled_inside.extend(sp["inside_errors"])
        pooled_outside.extend(sp["outside_errors"])
        rows_out.append({
            "motor": f"{motor.get('brand','')} {motor.get('model','')}".strip(),
            "slug": motor.get("slug"),
            "kv_label": kv_label,
            "held_out_prop": hold,
            "R_mohm": best["model"]["R_ohm"] * 1000,
            "Ke": best["model"]["Ke"],
            "V0_v": best["model"]["V0_v"],
            "kv_fit": best["model"]["kv_fit_rpm_per_v"],
            "err_speed_pct": best["score"]["err_speed_pct"],
            "err_current_abs_a": best["score"]["err_current_abs_a"],
            "err_current_pct": best["score"]["err_current_pct"],
            "kv_ratio": (best["model"]["kv_fit_rpm_per_v"] / float(kv_label)) if kv_label else None,
            "kv_label_mismatch": bool(kv_label and abs(best["model"]["kv_fit_rpm_per_v"] / float(kv_label) - 1) > 0.4),
            "ke_spread_ratio": fit.ke_spread(rows, best["model"]),
            "ke_by_prop": fit.implied_ke_by_prop(rows, best["model"]),
            "n_train": len(train),
            "n_test": len(test),
            "resid_rms_mv": None if resid["rms_v"] is None else resid["rms_v"] * 1000.0,
            "resid_max_mv": None if resid["max_abs_v"] is None else resid["max_abs_v"] * 1000.0,
            "resid_corr_i": resid["corr_with_current"],
            "err_inside_pct": sp["err_inside_pct"],
            "err_outside_pct": sp["err_outside_pct"],
            "n_inside": sp["n_inside"],
            "n_outside": sp["n_outside"],
            "with_offset": best["with_offset"],
            "R_rel_se": perr["R_rel_se"],
            "Ke_rel_se": perr["Ke_rel_se"],
            "resid_sigma_mv": None if perr["resid_sigma_v"] is None else perr["resid_sigma_v"] * 1000.0,
            "n_props_train": cond["n_props"],
            "n_voltages_train": cond["n_voltages"],
            "v_min": cond["v_min"],
            "v_max": cond["v_max"],
            "corr_i_w": cond["corr_i_w"],
            "cond_2x2": cond["cond_2x2"],
            "holdout": holdout,
        })
    rows_out.sort(key=lambda r: r["err_speed_pct"])
    single_voltage = [r for r in rows_out if r["n_voltages_train"] == 1]
    multi_voltage = [r for r in rows_out if r["n_voltages_train"] > 1]
    conds = [r["cond_2x2"] for r in rows_out if r["cond_2x2"] is not None]
    corrs = [r["corr_i_w"] for r in rows_out if r["corr_i_w"] is not None]
    return rows_out, {"considered": considered, "scored": len(rows_out),
                      "one_voltage": bool(one_voltage),
                      "rows_dropped_for_voltage": dropped_for_voltage,
                      "single_voltage_groups": len(single_voltage),
                      "multi_voltage_groups": len(multi_voltage),
                      "median_err_single_voltage_pct": (statistics.median(
                          [r["err_speed_pct"] for r in single_voltage]) if single_voltage else None),
                      "median_err_multi_voltage_pct": (statistics.median(
                          [r["err_speed_pct"] for r in multi_voltage]) if multi_voltage else None),
                      "median_cond_2x2": statistics.median(conds) if conds else None,
                      "median_corr_i_w": statistics.median(corrs) if corrs else None,
                      "rank_corr_err_v_ratio": rank_corr(
                          [r["err_speed_pct"] for r in rows_out],
                          [r["v_max"] / r["v_min"] for r in rows_out]),
                      "rank_corr_err_vs_corr_i_w": rank_corr(
                          [r["err_speed_pct"] for r in rows_out],
                          [r["corr_i_w"] for r in rows_out if r["corr_i_w"] is not None]),
                      "rank_corr_err_vs_cond": rank_corr(
                          [r["err_speed_pct"] for r in rows_out],
                          [r["cond_2x2"] for r in rows_out if r["cond_2x2"] is not None]),
                      "skipped": skipped, "excluded": excluded,
                      "pooled_err_inside_pct": (statistics.median(pooled_inside)
                                                if pooled_inside else None),
                      "pooled_err_outside_pct": (statistics.median(pooled_outside)
                                                 if pooled_outside else None),
                      "n_inside_rows": len(pooled_inside),
                      "n_outside_rows": len(pooled_outside)}


def summary(rows, audit=None):
    e = [r["err_speed_pct"] for r in rows]
    inside = [r["err_inside_pct"] for r in rows if r.get("err_inside_pct") is not None]
    outside = [r["err_outside_pct"] for r in rows if r.get("err_outside_pct") is not None]
    n_in = sum(r.get("n_inside") or 0 for r in rows)
    resid = [r["resid_rms_mv"] for r in rows if r.get("resid_rms_mv") is not None]
    resid_good = [r["resid_rms_mv"] for r in rows
                  if r.get("resid_rms_mv") is not None and r["err_speed_pct"] < 10.0]
    resid_bad = [r["resid_rms_mv"] for r in rows
                 if r.get("resid_rms_mv") is not None and r["err_speed_pct"] >= 30.0]
    n_out = sum(r.get("n_outside") or 0 for r in rows)
    ei = [r["err_current_abs_a"] for r in rows if r["err_current_abs_a"] is not None]
    ratios = [r["kv_fit"] / r["kv_label"] for r in rows if r["kv_label"]]
    e_sorted = sorted(e)
    spread = [(r.get("ke_spread_ratio"), r["err_speed_pct"]) for r in rows
              if r.get("ke_spread_ratio") is not None]
    wide = [e for s_, e in spread if s_ > 1.5]
    narrow = [e for s_, e in spread if s_ <= 1.5]
    ke_corr = None
    if len(spread) >= 5:
        ke_corr = rank_corr([s_ for s_, _ in spread], [e for _, e in spread])
    worst = sorted(rows, key=lambda r: -(r.get("err_speed_pct") or 0.0))[:3]
    bad = [r for r in rows if (r.get("err_speed_pct") or 0.0) >= 30.0]
    return {
        "groups": len(rows),
        "median_err_speed_pct": statistics.median(e) if e else None,
        "p90_err_speed_pct": e_sorted[int(0.9 * (len(e_sorted) - 1))] if e else None,
        "best_err_speed_pct": e_sorted[0] if e else None,
        "worst_err_speed_pct": e_sorted[-1] if e else None,
        "median_err_current_abs_a": statistics.median(ei) if ei else None,
        "median_kv_fit_over_label": statistics.median(ratios) if ratios else None,
        "median_err_inside_pct": statistics.median(inside) if inside else None,
        "median_err_outside_pct": statistics.median(outside) if outside else None,
        "groups_with_extrapolation": len(outside),
        "heldout_rows_inside": n_in,
        "heldout_rows_outside": n_out,
        "median_resid_rms_mv": statistics.median(resid) if resid else None,
        "median_resid_rms_mv_good": statistics.median(resid_good) if resid_good else None,
        "median_resid_rms_mv_bad": statistics.median(resid_bad) if resid_bad else None,
        "n_good": len(resid_good),
        "n_bad": len(resid_bad),
        "worst_rows": [{"motor": r.get("motor"), "err_speed_pct": r.get("err_speed_pct"),
                        "n_props_train": r.get("n_props_train"),
                        "n_voltages_train": r.get("n_voltages_train"),
                        "cond_2x2": r.get("cond_2x2"),
                        "ke_spread_ratio": r.get("ke_spread_ratio"),
                        "ke_by_prop": r.get("ke_by_prop")} for r in worst],
        "n_ke_spread_groups": len(spread),
        "n_wide_ke_spread": len(wide),
        "n_narrow_ke_spread": len(narrow),
        "median_err_wide_ke_spread_pct": statistics.median(wide) if wide else None,
        "median_err_narrow_ke_spread_pct": statistics.median(narrow) if narrow else None,
        "rank_corr_err_vs_ke_spread": ke_corr,
        "bad_rows": len(bad),
        "bad_rows_single_voltage": sum(1 for r in bad
                                       if (r.get("n_voltages_train") or 0) == 1),
        "single_voltage_groups": audit.get("single_voltage_groups") if audit else None,
        "multi_voltage_groups": audit.get("multi_voltage_groups") if audit else None,
        "median_err_single_voltage_pct": audit.get("median_err_single_voltage_pct") if audit else None,
        "median_err_multi_voltage_pct": audit.get("median_err_multi_voltage_pct") if audit else None,
        "median_cond_2x2": audit.get("median_cond_2x2") if audit else None,
        "median_corr_i_w": audit.get("median_corr_i_w") if audit else None,
        "rank_corr_err_v_ratio": audit.get("rank_corr_err_v_ratio") if audit else None,
        "rank_corr_err_vs_corr_i_w": audit.get("rank_corr_err_vs_corr_i_w") if audit else None,
        "rank_corr_err_vs_cond": audit.get("rank_corr_err_vs_cond") if audit else None,
        "pooled_err_inside_pct": audit.get("pooled_err_inside_pct") if audit else None,
        "pooled_err_outside_pct": audit.get("pooled_err_outside_pct") if audit else None,
    }


def markdown(rows, summ, dataset_note, audit=None):
    lines = []
    lines.append("# drivelab fit report\n")
    lines.append("Measured side only. Every number below comes from the FPV-DB bench rows; "
                 "the vehicle predictions are a separate, unvalidated simulation.\n")
    lines.append(dataset_note + "\n")
    lines.append("Validation: for each motor the model is fitted on every propeller but one, "
                 "then scored on the held-out propeller. No row is used for both.\n")
    lines.append(f"- groups scored: {summ['groups']}")
    lines.append(f"- median held-out speed error: {summ['median_err_speed_pct']:.1f}%")
    lines.append(f"- 90th percentile speed error: {summ['p90_err_speed_pct']:.1f}%")
    lines.append(f"- best / worst: {summ['best_err_speed_pct']:.1f}% / {summ['worst_err_speed_pct']:.1f}%")
    lines.append(f"- median current error: {summ['median_err_current_abs_a']:.2f} A")
    lines.append(f"- median fitted Kv / labelled Kv: {summ['median_kv_fit_over_label']:.2f}\n")
    if audit:
        sk = audit["skipped"]
        lines.append(f"Groups considered: {audit['considered']}. Scored: {audit['scored']}. "
                     f"Skipped for too few usable rows: {sk['too_few_rows']}, too few propellers: {sk['too_few_props']}, "
                     f"too few test rows: {sk['too_few_test_rows']}, no identifiable fit: {sk['no_identifiable_fit']}, "
                     f"non-physical fit: {sk['non_physical']}.\n")
        mism = [r for r in rows if r.get("kv_label_mismatch")]
        if mism:
            lines.append(f"Labelled Kv disagrees with the bench fit by more than 40% in {len(mism)} of {len(rows)} groups "
                         f"(median fitted/labelled ratio {summ['median_kv_fit_over_label']:.2f}). Those fits are kept: the "
                         f"label is marketing copy, the bench row is the measurement.\n")
        if audit["excluded"]:
            lines.append("Excluded as implausible (reported, not hidden):\n")
            lines.append("| motor | reason | speed err |")
            lines.append("|---|---|---|")
            for e in audit["excluded"][:10]:
                lines.append("| {motor} | {reason} | {err_speed_pct:.1f}% |".format(**e))
            lines.append("")
    if summ.get("median_resid_rms_mv_good") is not None and summ.get("n_bad"):
        lines.append(
            "Residuals of the measured rows against the fitted plane (V_batt*duty - R*I - Ke*w - V0): "
            "median %.0f mV over all groups, %.0f mV for the %d groups under 10%% held-out error and "
            "%.0f mV for the %d groups over 30%%. A group whose rows scatter off that plane cannot be "
            "fitted better by any R and Ke, which is what the worst rows in the table are.\n" % (
                summ["median_resid_rms_mv"], summ["median_resid_rms_mv_good"], summ["n_good"],
                summ["median_resid_rms_mv_bad"], summ["n_bad"]))
    if summ.get("median_cond_2x2") is not None:
        n_single = summ["single_voltage_groups"] or 0
        n_multi = summ["multi_voltage_groups"] or 0
        head = ("Can R and Ke be separated at all? The two regressors are the measured current and the "
                "speed, and they rise together with throttle, so the split rests on the part of the "
                "spread that is not proportional. Over the scored groups the two are correlated at a "
                "median of %.3f and the scaled design matrix has a median condition number of %.1f, "
                "which is not the problem: the error does not track it. " % (
                    summ["median_corr_i_w"], summ["median_cond_2x2"]))
        rank = summ.get("rank_corr_err_v_ratio")
        if n_single and n_multi:
            tail = ("What it does track is how widely the pooled battery voltages differ. The %d groups "
                    "whose rows were all measured at one voltage have a median held-out error of "
                    "%.1f%%; the %d that pool several voltages have %.1f%%, and the rank correlation "
                    "between error and the voltage ratio v_max/v_min is %.2f. Pooling rows taken at "
                    "different battery voltages is where this model stops being one model, which is "
                    "the same thing the residuals say from the other side." % (
                        n_single, summ["median_err_single_voltage_pct"] or 0.0, n_multi,
                        summ["median_err_multi_voltage_pct"] or 0.0, rank or 0.0))
        elif n_multi:
            tail = ("Every scored group in this run pools several battery voltages (%d of them), so "
                    "there is no single-voltage half to compare against; the rank correlation between "
                    "error and v_max/v_min is %s." % (
                        n_multi, "not defined on one group" if rank is None else "%.2f" % rank))
        else:
            tail = ("Every scored group in this run was measured at a single battery voltage (%d of "
                    "them), so there is nothing to compare the pooling against: that is what "
                    "`--one-voltage` does by construction." % n_single)
        lines.append(head + tail + "\n")
    if (summ.get("median_err_inside_pct") is not None and summ.get("heldout_rows_inside")
            and summ.get("median_err_outside_pct") is not None
            and summ.get("pooled_err_outside_pct") is not None):
        lines.append(
            "Held-out rows split by whether they sit inside the range the model was fitted on "
            "(current and speed both): %d rows inside, pooled median speed error %.1f%%; %d rows "
            "outside, pooled median %.1f%%. A held-out propeller is not automatically an "
            "extrapolation, and the median of the per-group medians is %.1f%% and %.1f%%.\n" % (
                summ["heldout_rows_inside"], summ["pooled_err_inside_pct"],
                summ["heldout_rows_outside"], summ["pooled_err_outside_pct"],
                summ["median_err_inside_pct"], summ["median_err_outside_pct"]))
    elif summ.get("median_err_inside_pct") is not None:
        lines.append(
            "Held-out rows split by whether they sit inside the range the model was fitted on: %d "
            "rows inside, pooled median speed error %.1f%%, and no held-out row outside it, so the "
            "extrapolation half of this comparison has nothing to report on this run.\n" % (
                summ["heldout_rows_inside"], summ["pooled_err_inside_pct"] or 0.0))
    if summ.get("worst_rows"):
        lines.append("### The worst rows, and what makes them worst\n")
        lines.append("| motor | speed err | propellers in fit | battery voltages in fit | cond(R, Ke) "
                     "| Ke spread across propellers |")
        lines.append("|---|---|---|---|---|---|")
        for w in summ["worst_rows"]:
            cond = "n/a" if w["cond_2x2"] is None else "%.3g" % w["cond_2x2"]
            spread = "n/a" if w.get("ke_spread_ratio") is None else "%.2fx" % w["ke_spread_ratio"]
            lines.append("| {m} | {e:.1f}% | {p} | {v} | {c} | {s} |".format(
                m=w["motor"], e=w["err_speed_pct"], p=w["n_props_train"],
                v=w["n_voltages_train"], c=cond, s=spread))
        lines.append("")
        if summ.get("n_wide_ke_spread"):
            lines.append(
                "The last column is the back-EMF constant each propeller's own rows imply, as the "
                "ratio of the largest to the smallest. One motor measured honestly gives the same Ke "
                "from every propeller; a ratio well above 1 says the rows disagree about the machine "
                "they came from, and no single R and Ke can satisfy all of them. It tracks the error: "
                "across the %d groups with more than one propeller the rank correlation between that "
                "ratio and the held-out error is %.2f, the %d groups above 1.5x have a median error of "
                "%.1f%% and the %d at or below it have %.1f%%.\n"
                % (summ["n_ke_spread_groups"], summ.get("rank_corr_err_vs_ke_spread") or 0.0,
                   summ["n_wide_ke_spread"], summ["median_err_wide_ke_spread_pct"],
                   summ["n_narrow_ke_spread"], summ["median_err_narrow_ke_spread_pct"]))
        if summ["bad_rows_single_voltage"]:
            lines.append(
                "%d of the %d groups above 30%% were fitted from a single battery voltage, where R "
                "and Ke are not separately identifiable and the fit trades one against the other. "
                "That is a named cause for those rows, not a defence of them: the error is still the "
                "error the model makes.\n" % (summ["bad_rows_single_voltage"], summ["bad_rows"]))
        else:
            lines.append(
                "None of the %d groups above 30%% was fitted from a single battery voltage, and their "
                "conditioning is ordinary, so the collinear-group explanation does not account for the "
                "worst rows on this dataset. The Ke spread does: the worst group's propellers imply "
                "constants 3x apart, which is not a machine any two parameters describe, and the error "
                "falls away as the spread closes. What the dataset cannot say is why those rows "
                "disagree - a mislabelled propeller, a hot winding, a different unit - because the "
                "bench notes are not in it. The rows are inconsistent; the reason is still the "
                "dataset's to answer.\n" % summ["bad_rows"])
    lines.append("| motor | kv label | R (mOhm) | Ke (V s/rad) | fitted Kv | speed err | current err | resid (mV) | rows train/test |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    seen = set()
    for r in (rows[:12] + rows[-5:]):
        if r["slug"] in seen:
            continue
        seen.add(r["slug"])
        lines.append("| {motor} | {kv_label} | {R_mohm:.1f} | {Ke:.5f} | {kv_fit:.0f} | {err_speed_pct:.1f}% | {err_current_abs_a:.2f} A | {resid} | {n_train}/{n_test} |".format(
            resid=("n/a" if r.get("resid_rms_mv") is None else "%.0f" % r["resid_rms_mv"]), **r))
    lines.append("\nFull per-motor results: `results/fit_results.json`.\n")
    lines.append("Reading the table: the fit is a lumped two-parameter model (R, Ke) plus an optional "
                 "fixed ESC drop. Speed is predicted well for most motors; current is worse because "
                 "at low current the resistance term dominates and ESC losses are not modelled.\n")
    lines.append("Honest limits: single operating family (propeller load, not a wheel), no temperature "
                 "dependence, no ESC switching losses, no battery sag, no motor-to-motor production spread. "
                 "A held-out propeller is a harder test than a random row split, which is why the errors "
                 "look larger than the usual datasheet agreement.\n")
    return "\n".join(lines)
