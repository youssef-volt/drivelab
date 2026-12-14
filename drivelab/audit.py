"""Which of the fitted groups can actually be used, and which bars say so.

`results/fit_results.json` scores 51 motor groups and the report shows the best twelve and the worst
five. That answers "how good is the best motor" but not the question someone building the car asks:
*which* of these motors do I pick, and how many are even usable? The evidence needed to answer it is
already computed per group and scattered across three analyses - the residual of the measured rows
against the fitted plane, the spread of battery voltages the group pools, and the standard errors the
fit puts on R and Ke. This module puts those side by side per group and counts how many survive.

The bars below are stated policy, not measurements. Each exists because something upstream showed
that failing it costs accuracy; `evidence()` checks that claim on this dataset instead of trusting it,
and reports any bar that does not actually separate good groups from bad ones.

Nothing here ranks motors by how fast they make the car. A group that fails a bar still has a fitted
R and Ke; the point is that they are not known well enough to quote a car number from.
"""
import statistics

#: (key, bar, label, why). A group passes when its number is at or below the bar.
BARS = (
    ("resid_rel", 0.02, "plane residual",
     "the measured rows scatter less than 2% of the bus voltage off "
     "V_batt*duty - R*I - Ke*w - V0"),
    ("v_ratio", 1.05, "one battery voltage",
     "the group pools voltages within 5%, so one lumped model can span it"),
    ("Ke_rel_se", 0.10, "Ke pinned to 10%",
     "the fit's own standard error on Ke is under 10%"),
    ("R_rel_se", 0.25, "R pinned to 25%",
     "the fit's own standard error on R is under 25%"),
    ("err_speed_pct", 10.0, "held-out prop agrees",
     "the model predicts an unseen propeller to within 10%"),
)


#: residual bars to show the count at, so the headline is not hostage to one number
RESID_BARS = (0.01, 0.02, 0.05)


def _get(row, key):
    if key == "v_ratio":
        vmin, vmax = row.get("v_min"), row.get("v_max")
        if not vmin:
            return None
        return vmax / vmin
    if key == "resid_rel":
        rms, vmax = row.get("resid_rms_mv"), row.get("v_max")
        if rms is None or not vmax:
            return None
        return (rms / 1000.0) / vmax
    return row.get(key)


def group(row):
    """The numbers the bars are read against, for one fit_results row."""
    out = {"motor": row["motor"], "rank": row.get("rank")}
    for key, _bar, _label, _why in BARS:
        out[key] = _get(row, key)
    out["fails"] = [label for (key, bar, label, _why) in BARS
                    if out[key] is not None and out[key] > bar]
    out["unmeasured"] = [label for (key, _bar, label, _why) in BARS if out[key] is None]
    out["passes"] = not out["fails"] and not out["unmeasured"]
    return out


def table(rows):
    """One entry per group, worst first: the groups to distrust lead the table.

    Sorted by how many bars the group fails, then by residual, so a reader who stops after five rows
    has read the five least trustworthy groups rather than the fastest ones.
    """
    groups = [group(dict(r, rank=i)) for i, r in enumerate(rows)]
    for g in groups:
        g["n_fails"] = len(g["fails"]) + len(g["unmeasured"])
    groups.sort(key=lambda g: (-g["n_fails"], -(g["resid_rel"] or 0.0)))
    return groups


def evidence(rows):
    """Does each bar actually separate the groups that hold up from the ones that do not?

    For every bar: how many groups pass it alone, and the median held-out speed error of the passers
    against the failers. A bar whose two medians are close is not doing work, and this reports that
    rather than assuming the bar was well chosen. The last bar is checked against the others only,
    since a group cannot be separated by its own score.
    """
    out = []
    for key, bar, label, _why in BARS:
        vals = [(g[key], g["err_speed_pct"]) for g in table(rows) if g[key] is not None]
        if key == "err_speed_pct":
            continue
        ok = [e for v, e in vals if v <= bar]
        bad = [e for v, e in vals if v > bar]
        out.append({
            "key": key, "label": label, "bar": bar, "n_pass": len(ok), "n_fail": len(bad),
            "median_err_pass": statistics.median(ok) if ok else None,
            "median_err_fail": statistics.median(bad) if bad else None,
            "separates": (bool(ok) and bool(bad)
                          and statistics.median(ok) < statistics.median(bad)),
        })
    return out


def funnel(rows, resid_bar=None):
    """How many groups survive all bars together, and how the count falls away.

    `resid_bar` overrides the plane-residual bar only, so the same funnel can be shown at a stricter
    and a looser residual without moving the other four.
    """
    groups = table(rows)
    alive = list(groups)
    steps = [{"label": "scored groups", "n": len(alive)}]
    for key, bar, label, _why in BARS:
        if key == "resid_rel" and resid_bar is not None:
            bar = resid_bar
        alive = [g for g in alive if g[key] is not None and g[key] <= bar]
        steps.append({"label": label, "n": len(alive)})
    return {"steps": steps, "usable": len(alive),
            "usable_motors": [g["motor"] for g in alive]}


def to_markdown(rows):
    groups = table(rows)
    fun = funnel(rows)
    ev = evidence(rows)
    lines = []
    lines.append("%d scored groups. %d survive every bar below; the rest are fitted but not "
                 "known well enough to quote a car number from.\n" % (len(groups), fun["usable"]))
    lines.append("| bar | groups passing | median held-out error, passing | failing | separates? |")
    lines.append("| --- | --- | --- | --- | --- |")
    for e in ev:
        lines.append("| %s | %d of %d | %s | %s | %s |" % (
            e["label"], e["n_pass"], e["n_pass"] + e["n_fail"],
            "-" if e["median_err_pass"] is None else "%.1f%%" % e["median_err_pass"],
            "-" if e["median_err_fail"] is None else "%.1f%%" % e["median_err_fail"],
            "yes" if e["separates"] else "no"))
    lines.append("")
    lines.append("| group | residual | v_max/v_min | Ke s.e. | R s.e. | speed err | fails |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- |")
    for g in groups[:10]:
        lines.append("| %s | %s | %s | %s | %s | %.1f%% | %s |" % (
            g["motor"],
            "-" if g["resid_rel"] is None else "%.2f%%" % (100 * g["resid_rel"]),
            "-" if g["v_ratio"] is None else "%.2f" % g["v_ratio"],
            "-" if g["Ke_rel_se"] is None else "%.1f%%" % (100 * g["Ke_rel_se"]),
            "-" if g["R_rel_se"] is None else "%.1f%%" % (100 * g["R_rel_se"]),
            g["err_speed_pct"],
            ", ".join(g["fails"] + g["unmeasured"]) or "none"))
    lines.append("")
    lines.append("Worst first: the ten least trustworthy groups, not the ten fastest. Residual is "
                 "the RMS leftover of the measured rows as a fraction of the group's bus voltage, so "
                 "a 4.2 V group and a 32 V group are held to the same standard.")
    lines.append("")
    lines.append("The residual bar is the one that decides most of this, so here is the count at "
                 "three of them, everything else unchanged: " + ", ".join(
                     "%.0f%% of bus gives %d usable" % (100 * b, funnel(rows, resid_bar=b)["usable"])
                     for b in RESID_BARS) + ".")
    return "\n".join(lines)
