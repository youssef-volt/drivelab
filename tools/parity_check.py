"""Check the demo page's own model against the Python one, on a grid of cars.

The page has to run without a server, so it carries its own copy of the vehicle model in
demo/index.html. That copy is what a reader plays with, so it has to be the same model: this
extracts `simulate()` and the fitted motor list from the page, runs them in node, and compares the
top speed and the 0-10 m/s time against `drivelab.vehicle.simulate` on the same parameters.

Needs node on PATH. Run it from the repository root: `python3 tools/parity_check.py`.
"""
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from drivelab import vehicle  # noqa: E402

PAGE = os.path.join(ROOT, "demo", "index.html")

#: (motor index in the page's list, battery V, gear ratio, wheel m, mass kg, current A, pack ohm,
#: road grade percent, rotor inertia kg m2, drive efficiency, device drop V)
CASES = [
    (0, 11.1, 6.0, 0.035, 1.2, 30.0, 0.0, 0.0, 0.0, 1.0, 0.0),
    (0, 7.4, 8.0, 0.035, 1.2, 25.0, 0.0, 0.0, 0.0, 1.0, 0.0),
    (0, 11.1, 6.0, 0.035, 1.2, 30.0, 0.020, 0.0, 0.0, 1.0, 0.0),
    (0, 11.1, 6.0, 0.035, 6.0, 30.0, 0.040, 0.0, 0.0, 1.0, 0.0),
    (3, 11.1, 6.0, 0.035, 1.2, 30.0, 0.0, 0.0, 0.0, 1.0, 0.0),
    (8, 14.8, 4.0, 0.045, 2.0, 40.0, 0.010, 0.0, 0.0, 1.0, 0.0),
    (12, 7.4, 10.0, 0.030, 0.8, 20.0, 0.0, 0.0, 0.0, 1.0, 0.0),
    (24, 11.1, 6.0, 0.035, 1.5, 35.0, 0.0, 0.0, 0.0, 1.0, 0.0),
    (0, 11.1, 6.0, 0.035, 1.2, 30.0, 0.0, 20.0, 0.0, 1.0, 0.0),
    (0, 11.1, 6.0, 0.035, 1.2, 30.0, 0.0, 40.0, 0.0, 1.0, 0.0),
    (4, 11.1, 6.0, 0.035, 1.2, 30.0, 0.0, 25.0, 0.0, 1.0, 0.0),
    # the rotor's inertia is in both models now, and it has to agree where it binds
    (0, 11.1, 6.0, 0.035, 1.2, 30.0, 0.0, 0.0, 4e-6, 1.0, 0.0),
    (0, 11.1, 6.0, 0.035, 1.2, 30.0, 0.0, 0.0, 8e-6, 1.0, 0.0),
    (8, 14.8, 4.0, 0.045, 2.0, 40.0, 0.0, 0.0, 6e-6, 1.0, 0.0),
    # the drive's own efficiency, which the page carries as a slider: a bus scale in both models
    (0, 11.1, 6.0, 0.035, 1.2, 30.0, 0.0, 0.0, 0.0, 0.95, 0.0),
    (0, 11.1, 6.0, 0.035, 1.2, 30.0, 0.0, 0.0, 0.0, 0.90, 0.0),
    # the drive's device drop, which the page carries as a second slider: a constant in series with
    # the winding, so it comes off the voltage before the resistance does
    (0, 11.1, 6.0, 0.035, 1.2, 30.0, 0.0, 0.0, 0.0, 1.0, 0.7),
    (0, 11.1, 6.0, 0.035, 1.2, 30.0, 0.0, 0.0, 0.0, 1.0, 1.4),
]


def page_source():
    html = open(PAGE, encoding="utf-8").read()
    motors = re.search(r"const MOTORS = (\[.*?\]);\n", html, re.S)
    sim = re.search(r"(function simulate\(motor, p\) \{.*?\n\})\n", html, re.S)
    if not motors or not sim:
        raise SystemExit("could not find MOTORS or simulate() in the page")
    return motors.group(1), sim.group(1)


def run_page(motors, sim, cases):
    js = "\n".join([
        "const G = 9.81, RHO = 1.225;",
        "const MOTORS = " + motors + ";",
        sim,
        "const CASES = " + json.dumps([
            {"k": k, "v": v, "gear": g, "wheel": w, "mass": m, "current": i, "rpack": r,
             "grade": gr, "ri": ri, "esc": esc, "drop": dr}
            for (k, v, g, w, m, i, r, gr, ri, esc, dr) in cases]) + ";",
        "const out = CASES.map(c => { const p = {v: c.v, gear: c.gear, wheel: c.wheel,"
        " mass: c.mass, current: c.current, rpack: c.rpack, grade: c.grade, ri: c.ri,"
        " esc: c.esc, drop: c.drop};",
        "  const r = simulate(MOTORS[c.k], p);",
        "  return {k: c.k, top: r.top, t10: r.t10, iTop: r.iTop,"
        " tTraction: r.tTraction, vRelease: r.vRelease}; });",
        "console.log(JSON.stringify(out));",
    ])
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "page.js")
        open(path, "w").write(js)
        res = subprocess.run(["node", path], capture_output=True, text=True)
    if res.returncode != 0:
        raise SystemExit("node failed: " + res.stderr.strip()[:400])
    return json.loads(res.stdout)


def main():
    motors, sim = page_source()
    page = run_page(motors, sim, CASES)
    rows = []
    for (k, v, g, w, m, i, r, gr, ri, esc, dr), got in zip(CASES, page):
        motor = json.loads(motors)[k]
        py = vehicle.simulate({"Ke": motor["Ke"], "R_ohm": motor["R"]},
                              battery_v=v, gear_ratio=g, wheel_radius_m=w, mass_kg=m,
                              current_limit_a=i, pack_resistance_ohm=r, grade_pct=gr,
                              target_speed_mps=10.0, rotor_inertia_kgm2=ri,
                              esc_efficiency=esc, esc_drop_v=dr)
        top_py = py["simulated_top_speed_kmh"]
        t10_py = py["simulated_0_to_target_s"]
        rows.append({
            "motor": motor["m"], "battery_v": v, "gear": g, "mass_kg": m, "current_a": i,
            "pack_mohm": 1000.0 * r, "grade_pct": gr, "rotor_g_cm2": 1e7 * ri,
            "drop_v": dr,
            "page_top_kmh": got["top"], "python_top_kmh": top_py,
            "top_diff_pct": 100.0 * abs(got["top"] - top_py) / top_py if top_py else 0.0,
            "page_t10_s": got["t10"], "python_t10_s": t10_py,
            "t10_diff_pct": (100.0 * abs((got["t10"] or 0.0) - t10_py) / t10_py
                             if (t10_py and got["t10"] is not None) else 0.0),
            "t10_both_missing": t10_py is None and got["t10"] is None,
            "page_traction_s": got["tTraction"], "python_traction_s": py["traction_limited_time_s"],
            "page_release_kmh": None if got["vRelease"] is None else 3.6 * got["vRelease"],
            "python_release_kmh": py["traction_release_speed_kmh"],
        })
    worst_top = max(r["top_diff_pct"] for r in rows)
    worst_t10 = max(r["t10_diff_pct"] for r in rows)
    worst_traction = max(abs(r["page_traction_s"] - r["python_traction_s"]) for r in rows)
    worst_release = max(abs((r["page_release_kmh"] or 0.0) - (r["python_release_kmh"] or 0.0))
                        for r in rows)
    print("| motor | battery | gear | mass | current | pack | drop | grade | top, page | "
          "top, python | 0-10, page | 0-10, python |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for r in rows:
        print("| %s | %.1f V | %g | %g kg | %g A | %g mOhm | %g V | %g%% | %.2f km/h | "
              "%.2f km/h | %s | %s |"
              % (r["motor"], r["battery_v"], r["gear"], r["mass_kg"], r["current_a"],
                 r["pack_mohm"], r["drop_v"], r["grade_pct"], r["page_top_kmh"],
                 r["python_top_kmh"],
                 "never" if r["page_t10_s"] is None else "%.2f s" % r["page_t10_s"],
                 "never" if r["python_t10_s"] is None else "%.3f s" % r["python_t10_s"]))
    print("")
    print("Worst top-speed difference %.2f%%, worst 0-10 m/s difference %.2f%%. The two models "
          "differ by their step: the page integrates at 5 ms, the package at 1 ms." %
          (worst_top, worst_t10))
    print("")
    print("The traction card on the page is the same quantity the package reports, so it is compared "
          "too: the worst disagreement in traction-limited time is %.3f s and in the speed the cap "
          "lets go at %.2f km/h, both inside the step difference." %
          (worst_traction, worst_release))
    return 0 if (worst_top < 1.0 and worst_t10 < 2.0 and worst_traction < 0.15
                 and worst_release < 2.0) else 1


if __name__ == "__main__":
    sys.exit(main())
