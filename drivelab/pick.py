"""Which fitted motor reaches a target speed at a given gear, and which of those the fit is good for.

`gear` answers the inverse question for one motor: what ratio reaches 40 km/h. The question a person
building the car asks next is across motors - which of the fitted groups gets there at the ratio I
have - and that question has a trap in it. Every group in `fit_results.json` is a model fitted to a
bench, and the groups are not equally good models: the worst one misses its own held-out propeller by
184.9%, so it can reach a target in the simulation and mean nothing. This module answers both halves
at once, so a speed and the error behind it are never read apart.

The ranking is by the fit's held-out speed error and not by the predicted speed. A group that reaches
the target with a 60% error has not shown that a car with that motor reaches it; it has shown that a
model nobody should use for that motor says so.
"""
import textwrap

from . import audit as audit_mod, gearing

#: short names for the audit's bars, so the table's last column fits a page
SHORT_BAR = {"plane residual": "residual", "one battery voltage": "voltage",
             "Ke pinned to 10%": "Ke", "R pinned to 25%": "R",
             "held-out prop agrees": "holdout"}

#: the error above which a group is reported as not usable for a design decision, percent. Kept as a
#: named number because it is the one the README quotes, but it is no longer the whole test: the
#: audit's bars are what the demo page uses, and two surfaces of the same repository disagreeing
#: about which motors are usable is worse than either bar on its own.
USABLE_ERR_PCT = 30.0


def pick(rows, target_kmh, gear, **car):
    """Every fitted group at one gear ratio: does it reach the target, and how good is its fit."""
    out = []
    for row in rows:
        motor = {"Ke": row["Ke"], "R_ohm": row["R_mohm"] / 1000.0}
        speed = gearing._top(motor, gear, **car)
        err = row.get("err_speed_pct")
        g = audit_mod.group(row)
        out.append({"motor": row["motor"], "held_out_prop": row.get("held_out_prop"),
                    "top_speed_kmh": float(speed), "reaches": bool(speed >= target_kmh),
                    "err_speed_pct": err,
                    "usable": bool(g["passes"]),
                    "why_not": list(g["fails"]) + list(g["unmeasured"])})
    # reaching first, then the fit quality: a motor that reaches the target with a bad model is not
    # a better answer than one that reaches it with a good one
    out.sort(key=lambda r: (not r["reaches"], r["err_speed_pct"]
                            if r["err_speed_pct"] is not None else 1e9))
    reaching = [r for r in out if r["reaches"]]
    return {"target_kmh": target_kmh, "gear": gear, "rows": out,
            "n_groups": len(out), "n_reach": len(reaching),
            "n_reach_usable": sum(1 for r in reaching if r["usable"]),
            "car": dict(gearing.DEMO, **car)}


def to_markdown(rep, show=8):
    car = rep["car"]
    lines = [textwrap.fill(
        "%d of %d fitted groups reach %.0f km/h at a %.2f gear ratio, %.1f V, %.1f kg, %.0f A: %d of "
        "those clear every bar in the audit. Ranked by the fit, not by the predicted speed."
        % (rep["n_reach"], rep["n_groups"], rep["target_kmh"], rep["gear"], car["battery_v"],
           car["mass_kg"], car["current_limit_a"], rep["n_reach_usable"]),
        width=100), "",
             "| motor | top speed there | held-out error | audit |",
             "| --- | --- | --- | --- |"]
    shown = 0
    for r in rep["rows"]:
        if not r["reaches"] or shown >= show:
            break
        err = "%.1f%%" % r["err_speed_pct"] if r["err_speed_pct"] is not None else "-"
        verdict = ("ok" if r["usable"]
                   else "fails " + ", ".join(SHORT_BAR.get(b, b) for b in r["why_not"]))
        lines.append("| %s | %.1f km/h | %s | %s |"
                     % (r["motor"], r["top_speed_kmh"], err, verdict))
        shown += 1
    if shown == 0:
        lines.append("| none | - | - | - |")
    return "\n".join(lines)
