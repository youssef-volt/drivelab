"""Runnable without pytest: python tests/test_drivelab.py"""
import json, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from drivelab import audit, fit, loadfamily, report, sensitivity, thermal, vehicle


def synthetic_rows(R=0.08, Ke=0.006, n=40):
    rows = []
    for k in range(n):
        w = 200 + k * 300.0
        i = 1.0 + k * 0.25
        v = 12.0
        d = (R * i + Ke * w) / v
        rows.append({"prop": "p%d" % (k % 4), "kv": 1600, "throttle": d * 100,
                     "voltage_v": v, "current_a": i, "rpm": w * 60 / (2 * math.pi),
                     "thrust_g": None})
    return rows


def test_fit_recovers_constants():
    rows = synthetic_rows()
    m = fit.fit_model(rows)
    assert abs(m["R_ohm"] - 0.08) < 1e-3, m
    assert abs(m["Ke"] - 0.006) < 1e-5, m
    s = fit.score(m, rows)
    assert s["err_speed_pct"] < 0.5, s


def test_split_is_by_prop():
    rows = synthetic_rows()
    tr, te = fit.split_by_prop(rows, "p0")
    assert {r["prop"] for r in tr} == {"p1", "p2", "p3"}
    assert {r["prop"] for r in te} == {"p0"}


def test_physically_valid_rejects_nonsense():
    ok, _ = fit.physically_valid({"R_ohm": 0.08, "Ke": 0.006, "kv_fit_rpm_per_v": 1600})
    assert ok
    ok, why = fit.physically_valid({"R_ohm": -1.0, "Ke": 0.006, "kv_fit_rpm_per_v": 1600})
    assert not ok and "resistance" in why
    ok, why = fit.physically_valid({"R_ohm": 0.08, "Ke": 0.0, "kv_fit_rpm_per_v": 0})
    assert not ok


def test_the_committed_vehicle_artifact_is_the_one_its_command_writes():
    """The documented step 3 run has to reproduce results/vehicle_sim.json, key for key."""
    import json
    import subprocess
    import sys
    import tempfile
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    committed = json.load(open(os.path.join(root, "results", "vehicle_sim.json")))["result"]
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable, "-m", "drivelab", "sim", "--fit",
                        os.path.join(root, "results", "fit_results.json"),
                        "--battery", "11.1", "--gear", "6", "--wheel", "0.035", "--mass", "1.2",
                        "--current", "30", "--target", "10", "--out", tmp],
                       cwd=root, check=True, capture_output=True)
        fresh = json.load(open(os.path.join(tmp, "vehicle_sim.json")))["result"]
    for key in ("simulated_top_speed_kmh", "peak_speed_kmh", "simulated_0_to_target_s",
                "current_at_top_speed_a"):
        assert fresh[key] == committed[key], (key, fresh[key], committed[key])
    assert len(fresh["trace"]) == len(committed["trace"])


def test_esc_efficiency_is_exactly_a_scaled_bus_and_nothing_else():
    """The drive's losses are one number, and the model says what that number means: the bus, scaled."""
    motor = {"Ke": 0.006, "R_ohm": 0.08}
    car = dict(sensitivity.DEMO)
    lossy = vehicle.simulate(motor, esc_efficiency=0.90, **car)
    scaled_car = dict(car, battery_v=car["battery_v"] * 0.90)
    scaled = vehicle.simulate(motor, **scaled_car)
    lossless = vehicle.simulate(motor, **car)
    assert abs(lossy["simulated_top_speed_kmh"] - scaled["simulated_top_speed_kmh"]) < 1e-9
    assert lossy["simulated_top_speed_kmh"] < lossless["simulated_top_speed_kmh"]
    # and the tax lands on the top of the range: the launch is the tyre's limit, not the bus's
    rep = vehicle.esc_loss(motor, **car)
    rows = {r["efficiency"]: r for r in rep["rows"]}
    assert rows[1.0]["top_delta_pct"] == 0.0
    assert rows[0.95]["top_delta_pct"] < -3.0
    assert rows[0.85]["t10_s"] is None, "a car whose top speed is under the target has no 0-10 time"


def test_pack_resistance_sags_the_bus_and_obeys_the_voltage_equation():
    """A pack that sags has to cost speed, and by the amount the voltage equation says."""
    import json
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    doc = json.load(open(os.path.join(root, "results", "fit_results.json")))
    best = doc["rows"][0]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    kw = dict(battery_v=11.1, gear_ratio=6.0, wheel_radius_m=0.035, mass_kg=1.2,
              current_limit_a=30.0, target_speed_mps=10.0, t_end=4.0)
    clean = vehicle.simulate(motor, **kw)
    sagged = vehicle.simulate(motor, pack_resistance_ohm=0.040, **kw)
    assert sagged["simulated_top_speed_mps"] < clean["simulated_top_speed_mps"], (
        sagged["simulated_top_speed_mps"], clean["simulated_top_speed_mps"])
    assert clean["assumptions"]["pack_resistance_ohm"] == 0.0
    # the current at any point is the one the sagged bus can push: (v - Ke w) / (R + R_pack)
    p = sagged["trace"][-1]
    w_motor = p["v"] / 0.035 * 6.0
    want = (11.1 - motor["Ke"] * w_motor) / (motor["R_ohm"] + 0.040)
    assert abs(min(30.0, max(0.0, want)) - p["i"]) < 0.02, (want, p["i"])   # the trace rounds


def test_the_committed_demo_page_is_the_one_its_builder_writes():
    """The page in the repository has to be the page tools/build_demo.py produces from results/."""
    import subprocess
    import sys
    import tempfile
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "index.html")
        subprocess.run([sys.executable, os.path.join(root, "tools", "build_demo.py"), out],
                       cwd=root, check=True, capture_output=True)
        fresh = open(out, encoding="utf-8").read()
    committed = open(os.path.join(root, "demo", "index.html"), encoding="utf-8").read()
    assert fresh == committed, "demo/index.html is not what build_demo.py writes from results/"
    # and the page has to show the cause measure beside the error it explains
    assert "Ke spread" in committed
    assert "rank correlation 0.71" in committed


def test_the_committed_thermal_artifact_is_the_one_its_command_writes():
    """The committed thermal run has to be the run the README documents, not an older one.

    It was a --t-end 60 run while the README said 120, and the thermal command also overwrote the
    vehicle figure, so neither artifact was what its own documented command produced.
    """
    import json
    import subprocess
    import sys
    import tempfile
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    committed = json.load(open(os.path.join(root, "results", "thermal_sim.json")))["result"]
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable, "-m", "drivelab", "sim", "--thermal", "--current", "30",
                        "--grade", "30", "--mass", "6", "--t-end", "120", "--out", tmp],
                       cwd=root, check=True, capture_output=True)
        fresh = json.load(open(os.path.join(tmp, "thermal_sim.json")))["result"]
    assert len(fresh["trace"]) == len(committed["trace"]), (len(fresh["trace"]), len(committed["trace"]))
    assert abs(fresh["peak_speed_kmh"] - committed["peak_speed_kmh"]) < 1e-9
    assert abs(fresh["continuous_current_a"] - committed["continuous_current_a"]) < 1e-9
    assert fresh["overheat_at_s"] == committed["overheat_at_s"], (fresh["overheat_at_s"], committed["overheat_at_s"])
    # and the thermal run must not write the vehicle figure the vehicle section shows
    assert not os.path.exists(os.path.join(tmp, "vehicle_plot.png"))


def test_ke_spread_is_one_when_the_propellers_agree():
    # the same machine measured on two propellers implies the same Ke from both
    rows = synthetic_rows()
    m = fit.fit_model(rows)
    spread = fit.ke_spread(rows, m)
    assert spread is not None and abs(spread - 1.0) < 0.05, spread
    by = fit.implied_ke_by_prop(rows, m)
    assert set(by) == {"p0", "p1", "p2", "p3"}, by
    assert all(abs(v - 0.006) < 2e-4 for v in by.values()), by


def test_ke_spread_sees_a_group_whose_rows_disagree():
    # two propellers whose rows imply different constants, which is what a mislabelled or
    # mismatched bench row looks like in the voltage equation: no single Ke satisfies both
    R, v = 0.08, 12.0
    rows = []
    for prop, ke in (("a", 0.006), ("b", 0.003)):
        for k in range(20):
            w = 200 + k * 300.0
            i = 1.0 + k * 0.25
            d = (R * i + ke * w) / v
            rows.append({"prop": prop, "kv": 1600, "throttle": d * 100, "voltage_v": v,
                         "current_a": i, "rpm": w * 60 / (2 * math.pi), "thrust_g": None})
    m = fit.fit_model(rows)
    spread = fit.ke_spread(rows, m)
    assert spread is not None and spread > 1.5, spread
    by = fit.implied_ke_by_prop(rows, m)
    assert by["a"] > by["b"], by


def test_the_committed_report_carries_the_ke_spread_and_the_readme_quotes_it():
    import json
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    doc = json.load(open(os.path.join(root, "results", "fit_results.json")))
    rows = doc["rows"] if isinstance(doc, dict) else doc
    worst = max(rows, key=lambda r: r["err_speed_pct"])
    assert worst["motor"] == "BrotherHobby VY 1507", worst["motor"]
    assert abs(worst["ke_spread_ratio"] - 3.02) < 0.02, worst["ke_spread_ratio"]
    assert len(worst["ke_by_prop"]) == 3, worst["ke_by_prop"]
    readme = open(os.path.join(root, "README.md")).read()
    for v in sorted(worst["ke_by_prop"].values()):
        assert "%.4f" % v in readme, "the README has to quote %.4f" % v
    assert "%.1fx" % worst["ke_spread_ratio"] in readme
    report_md = open(os.path.join(root, "results", "fit_report.md")).read()
    assert "| %.2fx |" % worst["ke_spread_ratio"] in report_md
    assert "Ke spread across propellers" in report_md
    assert "per-propeller spread" in readme, "the README has to name the cause it now measures"


def test_label_mismatch_is_not_an_exclusion():
    # a good fit must survive a label that disagrees with it
    ok, _ = fit.physically_valid({"R_ohm": 0.08, "Ke": 0.006, "kv_fit_rpm_per_v": 3000})
    assert ok


def test_vehicle_is_physically_sane():
    m = {"Ke": 0.006, "R_ohm": 0.08}
    res = vehicle.simulate(m, battery_v=7.4, gear_ratio=8, wheel_radius_m=0.035,
                           mass_kg=1.2, current_limit_a=25)
    assert 0 < res["simulated_top_speed_mps"] < 60
    assert res["simulated_top_speed_mps"] > 3
    assert res["note"].startswith("simulation only")


def test_thermal_limits_scale_the_right_way():
    from drivelab import thermal
    low = thermal.continuous_current(0.05)
    high = thermal.continuous_current(0.20)
    assert low > high, (low, high)
    # a quarter of the resistance carries twice the current for the same heat
    assert abs(thermal.continuous_current(0.05) / thermal.continuous_current(0.20) - 2.0) < 1e-9
    # the hot column is lower than the cold one, because copper gains resistance with heat
    assert thermal.continuous_current(0.1, hot=True) < thermal.continuous_current(0.1)
    # duty cycle: twice the continuous current may run a quarter of the time
    assert abs(thermal.duty_cycle(20.0, 10.0) - 0.25) < 1e-12
    assert thermal.duty_cycle(5.0, 10.0) == 1.0
    # the first-order rise reaches 63% of the steady state at one time constant
    tau = thermal.thermal_time_constant(2.0, 8.0)
    steady = thermal.temperature_rise(10.0, 0.1, 2.0, 8.0, t_s=1e6)
    at_tau = thermal.temperature_rise(10.0, 0.1, 2.0, 8.0, t_s=tau)
    assert abs(at_tau / steady - (1 - math.exp(-1))) < 1e-9


def test_cold_simulation_is_unchanged_without_thermal():
    m = {"Ke": 0.006, "R_ohm": 0.05}
    kw = dict(battery_v=7.4, gear_ratio=8.0, wheel_radius_m=0.035, mass_kg=1.2,
              current_limit_a=25.0, t_end=30.0)
    a = vehicle.simulate(m, **kw)
    b = vehicle.simulate(m, **kw, thermal=None)
    assert "overheat_at_s" not in a and "winding_temp_c_end" not in a, sorted(a)
    assert abs(a["simulated_top_speed_mps"] - b["simulated_top_speed_mps"]) < 1e-12


def test_winding_settles_at_the_steady_rise_below_the_rating():
    # stalled vehicle, constant current: the lump has a closed-form steady state
    m = {"Ke": 0.0, "R_ohm": 0.05}
    res = vehicle.simulate(m, battery_v=1.0, gear_ratio=1.0, wheel_radius_m=0.035,
                           mass_kg=1e6, current_limit_a=5.0, t_end=120.0,
                           thermal={"rth_k_per_w": 2.0, "cth_j_per_k": 8.0,
                                    "t_amb_c": 25.0, "t_max_c": 120.0})
    steady = 25.0 + 5.0 ** 2 * 0.05 * 2.0          # i^2 R Rth = 2.5 K
    assert res["overheat_at_s"] is None, res["overheat_at_s"]
    assert abs(res["winding_temp_c_end"] - steady) < 0.4, (res["winding_temp_c_end"], steady)


def test_overheating_comes_sooner_on_a_steeper_climb():
    # 60 C limit, not the 120 C default: at 120 C this cell does not overheat on any grade tested,
    # because the current falls away as the motor speeds up and the loss with it
    m = {"Ke": 0.0058, "R_ohm": 0.05}
    times, peaks = [], []
    for grade in (25.0, 30.0, 40.0):
        res = vehicle.simulate(m, battery_v=7.4, gear_ratio=8.0, wheel_radius_m=0.035,
                               mass_kg=6.0, current_limit_a=30.0, t_end=60.0,
                               grade_pct=grade,
                               thermal={"rth_k_per_w": 4.0, "cth_j_per_k": 8.0,
                                        "t_amb_c": 25.0, "t_max_c": 60.0})
        times.append(res["overheat_at_s"])
        peaks.append(res["winding_temp_c_max"])
        assert res["overheat_at_s"] is not None, (grade, res["winding_temp_c_max"])
        assert abs(res["continuous_current_a"]
                   - thermal.continuous_current(0.05, 4.0, 25.0, 60.0, hot=True)) < 1e-9
    assert times[0] > times[1] > times[2], times
    assert peaks[0] < peaks[1] < peaks[2], peaks


def test_a_worse_thermal_path_overheats_sooner():
    m = {"Ke": 0.0058, "R_ohm": 0.05}
    kw = dict(battery_v=7.4, gear_ratio=8.0, wheel_radius_m=0.035, mass_kg=6.0,
              current_limit_a=30.0, t_end=60.0, grade_pct=30.0)
    good = vehicle.simulate(m, **kw, thermal={"rth_k_per_w": 1.0, "cth_j_per_k": 8.0, "t_max_c": 60.0})
    bad = vehicle.simulate(m, **kw, thermal={"rth_k_per_w": 4.0, "cth_j_per_k": 8.0, "t_max_c": 60.0})
    assert bad["overheat_at_s"] is not None and good["overheat_at_s"] is None, (
        good["overheat_at_s"], bad["overheat_at_s"])
    assert bad["winding_temp_c_max"] > good["winding_temp_c_max"], (
        good["winding_temp_c_max"], bad["winding_temp_c_max"])
    # a worse path also means a lower continuous rating, by 1/sqrt(rth)
    assert bad["continuous_current_a"] < good["continuous_current_a"] / 1.9, (
        good["continuous_current_a"], bad["continuous_current_a"])


def test_rotor_node_has_both_limits_exact():
    # a short air gap puts the magnet on the winding, an infinite one leaves it at ambient
    tight = vehicle.rotor_node(80.0, 25.0, r_wr_k_per_w=1e-9, r_ra_k_per_w=4.0, r_wa_k_per_w=2.0)
    loose = vehicle.rotor_node(80.0, 25.0, r_wr_k_per_w=1e9, r_ra_k_per_w=4.0, r_wa_k_per_w=2.0)
    assert abs(tight["t_rotor_c"] - 80.0) < 1e-6
    assert abs(loose["t_rotor_c"] - 25.0) < 1e-3
    # the divider is the rotor's share of the winding's rise, and the parallel path cools the
    # winding by the ratio of the two resistances
    node = vehicle.rotor_node(80.0, 25.0, r_wr_k_per_w=1.0, r_ra_k_per_w=4.0, r_wa_k_per_w=2.0)
    assert abs(node["t_rotor_c"] - (25.0 + 55.0 * 4.0 / 5.0)) < 1e-12
    assert abs(node["r_eff_k_per_w"] - 1.0 / (1.0 / 2.0 + 1.0 / 5.0)) < 1e-12
    assert node["winding_scale"] < 1.0


def test_rotor_node_moves_the_car_the_right_way():
    # the repo's own fitted motor, so the table this builds is the one the README quotes
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "results", "fit_results.json")) as fh:
        best = json.load(fh)["rows"][0]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    rep = vehicle.rotor_node_rows(motor, battery_v=11.1, gear_ratio=6.0, wheel_radius_m=0.035,
                                  current_limit_a=30.0, target_speed_mps=10.0, mass_kg=6.0,
                                  grade_pct=0.0, t_end=180.0, foldback=True)
    rows = rep["rows"]
    # the worst case is the hottest magnet, the lowest Ke and the fastest car
    assert rows[0]["t_rotor_c"] == rep["winding_peak_c"]
    assert rows[0]["top_kmh"] == max(r["top_kmh"] for r in rows)
    assert rows[0]["t10_s"] == min(r["t10_s"] for r in rows)
    # and every step towards a cooler magnet is monotone in all three
    finite = [r for r in rows if r["r_wr_k_per_w"] != float("inf")]
    for a, b in zip(finite, finite[1:]):
        assert b["t_rotor_c"] < a["t_rotor_c"]
        assert b["ke"] > a["ke"]
        assert b["top_kmh"] < a["top_kmh"]
        assert b["t10_s"] > a["t10_s"]
    # the worst case is worth more than nothing but not a lot: the whole spread is under 2 km/h
    assert 0.5 < rows[0]["top_kmh"] - rows[-1]["top_kmh"] < 2.0
    text = open(os.path.join(root, "README.md")).read()
    for line in vehicle.rotor_node_markdown(rep).splitlines():
        if line.startswith("|"):
            assert line in text, line


def test_the_rotor_source_is_a_cube_and_a_square_and_nothing_at_rest():
    rest = vehicle.rotor_loss_w(0.0)
    assert rest["total_w"] == 0.0
    # eight times the speed is 512 times the windage and 64 times the eddy
    a, b = vehicle.rotor_loss_w(200.0), vehicle.rotor_loss_w(1600.0)
    assert abs(b["windage_w"] / a["windage_w"] - 512.0) < 1e-9
    assert abs(b["eddy_w"] / a["eddy_w"] - 64.0) < 1e-9


def test_the_source_sits_above_the_divider_by_its_own_loss_times_its_own_path():
    rows = vehicle.rotor_source_rows()
    # the divider does not move with speed: it is the winding's heat, and that is the same at every row
    assert len({round(r["divider_c"], 9) for r in rows}) == 1
    # and the rise is exactly P R_ra, growing with the speed
    assert all(abs(r["t_rotor_c"] - (r["divider_c"] + r["loss_w"] * 4.0)) < 1e-9 for r in rows)
    assert all(b["loss_w"] > a["loss_w"] for a, b in zip(rows, rows[1:]))
    # worth nothing at the bottom of the range and kelvin at the top, which is the point
    assert rows[0]["source_rise_k"] < 0.2 and rows[-1]["source_rise_k"] > 4.0
    text = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             "README.md")).read()
    for line in vehicle.rotor_source_markdown(rows).splitlines():
        if line.startswith("|"):
            assert line in text, line


def test_range_split_tells_interpolation_from_extrapolation():
    train = [{"prop": "a", "kv": 1600, "throttle": 50, "voltage_v": 12.0, "current_a": 2.0,
              "rpm": 6000.0, "thrust_g": None},
             {"prop": "b", "kv": 1600, "throttle": 50, "voltage_v": 12.0, "current_a": 4.0,
              "rpm": 4000.0, "thrust_g": None}]
    inside = {"prop": "c", "kv": 1600, "throttle": 50, "voltage_v": 12.0, "current_a": 3.0,
              "rpm": 5000.0, "thrust_g": None}
    outside = {"prop": "c", "kv": 1600, "throttle": 50, "voltage_v": 12.0, "current_a": 9.0,
               "rpm": 5000.0, "thrust_g": None}
    assert fit.in_training_range(train, inside) is True
    assert fit.in_training_range(train, outside) is False


def test_extrapolated_rows_score_worse_than_rows_inside_the_range():
    rows = synthetic_rows()
    train = [r for r in rows if r["prop"] != "p0"]
    test = [r for r in rows if r["prop"] == "p0"]
    model = fit.fit_model(train)
    sp = fit.score_split(model, train, test)
    assert sp["n_inside"] + sp["n_outside"] == len(test), sp
    assert sp["err_inside_pct"] is not None and sp["err_inside_pct"] < 5.0, sp
    # a row pushed well outside the fitted current and speed range must be worse
    far = dict(test[0])
    far["current_a"] = max(r["current_a"] for r in train) * 3.0
    far["rpm"] = max(r["rpm"] for r in train) * 2.0
    sp2 = fit.score_split(model, train, [far])
    assert sp2["n_outside"] == 1 and sp2["n_inside"] == 0, sp2
    assert sp2["err_outside_pct"] > sp["err_inside_pct"], (sp2, sp)


def test_residuals_vanish_for_a_row_that_sits_on_the_plane():
    rows = synthetic_rows()
    model = fit.fit_model(rows)
    res = fit.residuals(model, rows)
    assert res["n"] == len(rows)
    assert res["rms_v"] < 1e-6, res["rms_v"]


def test_residuals_report_a_row_that_does_not_fit():
    rows = synthetic_rows()
    model = fit.fit_model(rows)
    bad = dict(rows[0])
    # 500 mV of extra drop the model cannot see: the residual is measured against the *effective*
    # voltage V_batt*duty, so the duty has to carry the offset, not the battery voltage
    bad["throttle"] = bad["throttle"] + 0.5 / bad["voltage_v"] * 100.0
    res = fit.residuals(model, [bad])
    assert abs(abs(res["rms_v"]) - 0.5) < 0.02, res["rms_v"]
    assert abs(res["max_abs_v"] - 0.5) < 0.02, res["max_abs_v"]


def test_scattered_rows_show_a_bigger_residual_than_clean_ones():
    clean = synthetic_rows()
    scattered = [dict(r) for r in clean]
    for k, r in enumerate(scattered):
        r["voltage_v"] = r["voltage_v"] + (0.15 if k % 2 else -0.15)
    m_clean = fit.fit_model(clean)
    m_scat = fit.fit_model(scattered)
    r_clean = fit.residuals(m_clean, clean)
    r_scat = fit.residuals(m_scat, scattered)
    assert r_scat["rms_v"] > 10 * r_clean["rms_v"], (r_scat["rms_v"], r_clean["rms_v"])

def test_conditioning_sees_a_collinear_group():
    # one prop, one voltage: current and speed are proportional, so R and Ke cannot be separated
    rows = [{"prop": "p0", "voltage_v": 12.0, "current_a": 1.0 + 0.3 * k,
             "rpm": (200.0 + 60.0 * k) * 60 / (2 * math.pi), "throttle": 30.0 + 4 * k,
             "kv": 1600, "thrust_g": None} for k in range(10)]
    one = fit.conditioning(rows)
    assert one["n_props"] == 1 and one["n_voltages"] == 1
    assert one["corr_i_w"] > 0.999, one
    assert one["cond_2x2"] > 50, one
    # a second voltage breaks the proportionality and the design matrix improves
    spread = rows + [dict(r, voltage_v=16.0, current_a=r["current_a"] * 1.4) for r in rows]
    two = fit.conditioning(spread)
    assert two["n_voltages"] == 2
    assert two["corr_i_w"] < one["corr_i_w"], (one["corr_i_w"], two["corr_i_w"])
    assert two["cond_2x2"] < one["cond_2x2"], (one["cond_2x2"], two["cond_2x2"])


def test_conditioning_handles_a_degenerate_group():
    flat = [{"prop": "p0", "voltage_v": 12.0, "current_a": 2.0, "rpm": 5000.0,
             "throttle": 40.0, "kv": 1600, "thrust_g": None} for _ in range(6)]
    c = fit.conditioning(flat)
    assert c["corr_i_w"] is None and c["cond_2x2"] is None, c


def test_rank_correlation_is_scale_free():
    a = [1.0, 2.0, 3.0, 4.0, 5.0]
    b = [0.1, 0.2, 0.3, 0.4, 0.5]
    assert abs(report.rank_corr(a, b) - 1.0) < 1e-12
    assert abs(report.rank_corr(a, list(reversed(b))) + 1.0) < 1e-12
    assert report.rank_corr([1.0, 2.0], [1.0, 2.0]) is None


def test_dominant_voltage_rows_keeps_the_common_voltage():
    rows = ([{"prop": "a", "voltage_v": 12.0, "current_a": 1.0 + k, "rpm": 1000.0 * k,
              "throttle": 50.0, "kv": 1600, "thrust_g": None} for k in range(5)]
            + [{"prop": "b", "voltage_v": 16.0, "current_a": 2.0, "rpm": 2000.0,
                "throttle": 40.0, "kv": 1600, "thrust_g": None} for _ in range(2)])
    kept, dropped = report.dominant_voltage_rows(rows)
    assert dropped == 2 and len(kept) == 5, (dropped, len(kept))
    assert {r["voltage_v"] for r in kept} == {12.0}
    # a tie goes to the lower voltage, so the choice is deterministic rather than dict-ordered
    tie = [{"prop": "a", "voltage_v": v, "current_a": 1.0, "rpm": 1000.0, "throttle": 50.0,
            "kv": 1600, "thrust_g": None} for v in (16.0, 12.0)]
    kept_tie, dropped_tie = report.dominant_voltage_rows(tie)
    assert dropped_tie == 1 and {r["voltage_v"] for r in kept_tie} == {12.0}, kept_tie


def _tiny_dataset():
    """Three propellers, one motor, two battery voltages: enough for the whole pipeline to run."""
    motor = {"brand": "T", "model": "M", "slug": "t-m",
             "specs": {"kv_options": [1600], "thrust_table": []}}
    # each propeller loads the motor differently at the same speed, which is what lets R and Ke be
    # separated inside one battery voltage
    for n, prop in enumerate(("p1", "p2", "p3")):
        for k in range(5):
            motor["specs"]["thrust_table"].append({
                "prop_key": prop, "kv": 1600, "throttle": 30.0 + 10 * k, "voltage_v": 12.0,
                "current_a": 1.0 + 0.9 * n + 0.4 * k + 0.05 * k * k,
                "rpm": 3000.0 + 2500 * k + 400.0 * n, "thrust_g": 100.0})
    for prop in ("p1", "p2"):
        motor["specs"]["thrust_table"].append({
            "prop_key": prop, "kv": 1600, "throttle": 40.0, "voltage_v": 16.0,
            "current_a": 3.0, "rpm": 9000.0, "thrust_g": 150.0})
    return {"generated": "test", "count": 1, "license": "CC BY 4.0", "items": [motor]}


def test_every_motor_row_carries_its_own_residual():
    """The table used to give one aggregate residual sentence; each row now shows its own scatter."""
    def row(name, err, resid, props=3, volts=2):
        return {"motor": name, "err_speed_pct": err, "resid_rms_mv": resid, "n_props_train": props,
                "n_voltages_train": volts, "cond_2x2": 5.0, "kv_label": 1600, "kv_fit": 1600.0,
                "R_mohm": 80.0, "Ke": 0.006, "err_current_abs_a": 0.1, "n_train": 20, "n_test": 8,
                "slug": name}
    rows = [row("a", 4.0, 108.4), row("b", 9.0, None), row("c", 40.0, 512.0)]
    md = report.markdown(rows, report.summary(rows), "Dataset: test.", None)
    assert "| resid (mV) |" in md
    assert "| 108 |" in md and "| 512 |" in md
    assert "| n/a |" in md, "a row without a residual has to say so rather than print 0"


def test_the_worst_rows_are_named_with_the_reason_they_are_worst():
    """The report has to say why the worst rows are worst, not just how bad they are."""
    def row(name, err, props, volts, cond):
        return {"motor": name, "err_speed_pct": err, "n_props_train": props,
                "n_voltages_train": volts, "cond_2x2": cond, "kv_label": 1600,
                "kv_fit": 1600.0, "R_mohm": 80.0, "Ke": 0.006, "err_current_abs_a": 0.1,
                "n_train": 20, "n_test": 8, "slug": name, "resid_rms_mv": 100.0}
    rows = [row("good", 4.0, 3, 2, 4.0),
            row("bad-single", 180.0, 3, 1, None),
            row("bad-multi", 40.0, 3, 2, 900.0),
            row("mid", 12.0, 2, 1, None)]
    summ = report.summary(rows)
    assert summ["bad_rows"] == 2, summ["bad_rows"]
    assert summ["bad_rows_single_voltage"] == 1, summ["bad_rows_single_voltage"]
    assert [w["motor"] for w in summ["worst_rows"]] == ["bad-single", "bad-multi", "mid"]
    md = report.markdown(rows, summ, "Dataset: test.", None)
    assert "The worst rows, and what makes them worst" in md
    assert "1 of the 2 groups above 30% were fitted from a single battery voltage" in md, md
    assert "| bad-single | 180.0% | 3 | 1 | n/a |" in md, md


def test_the_one_voltage_mode_runs_end_to_end_and_says_so():
    import json
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
        json.dump(_tiny_dataset(), fh)
        path = fh.name
    rows_pooled, audit_pooled = report.fit_dataset(path, min_rows=8, min_props=2)
    rows_one, audit_one = report.fit_dataset(path, min_rows=8, min_props=2, one_voltage=True)
    os.unlink(path)
    assert audit_pooled["one_voltage"] is False and audit_pooled["rows_dropped_for_voltage"] == 0
    assert audit_one["one_voltage"] is True and audit_one["rows_dropped_for_voltage"] == 2
    assert len(rows_pooled) == len(rows_one) == 1, (len(rows_pooled), len(rows_one))
    # the report has to render in the mode where every group ends up with a single voltage: there
    # is no multi-voltage group left to compare against, and that used to raise on a None format
    md = report.markdown(rows_one, report.summary(rows_one, audit_one), "Dataset: test.", audit_one)
    assert "Every scored group in this run was measured at a single battery voltage" in md, md[-600:]
    md_pooled = report.markdown(rows_pooled, report.summary(rows_pooled, audit_pooled),
                                "Dataset: test.", audit_pooled)
    assert "Can R and Ke be separated at all?" in md_pooled


def test_parameter_errors_scale_with_the_residual():
    rows = synthetic_rows()
    model = fit.fit_model(rows)
    clean = fit.parameter_errors(rows, model)
    assert clean["R_se"] is not None and clean["Ke_se"] is not None
    assert clean["resid_sigma_v"] < 1e-9, clean["resid_sigma_v"]
    # doubling the scatter should double the standard error, not quadruple it or leave it alone
    noisy = [dict(r) for r in rows]
    for k, r in enumerate(noisy):
        r["voltage_v"] = r["voltage_v"] + (0.1 if k % 2 else -0.1)
    noisy_model = fit.fit_model(noisy, robust=False)
    err = fit.parameter_errors(noisy, noisy_model)
    assert err["resid_sigma_v"] > 0.05, err["resid_sigma_v"]
    assert err["Ke_se"] > clean["Ke_se"]


def test_a_worse_ke_makes_the_simulated_car_slower():
    row = {"motor": "m", "Ke": 0.00584, "R_mohm": 160.0, "Ke_rel_se": 0.02, "R_rel_se": 0.03}
    slow = sensitivity.one(row, 2, 0)      # +2 sigma on Ke: less speed per volt
    base = sensitivity.one(row, 0, 0)
    assert slow["top_speed_kmh"] < base["top_speed_kmh"], (slow, base)


def test_the_sensitivity_envelope_contains_the_fitted_point():
    row = {"motor": "m", "Ke": 0.00584, "R_mohm": 160.0, "Ke_rel_se": 0.02, "R_rel_se": 0.03}
    rep = sensitivity.report(row)
    assert rep["top_speed_kmh_min"] <= rep["base"]["top_speed_kmh"] <= rep["top_speed_kmh_max"]
    assert rep["top_speed_spread_pct"] > 0.0
    assert len(rep["rows"]) == 25, len(rep["rows"])
    md = sensitivity.to_markdown(rep)
    assert "top speed" in md and "spread" in md


def test_sensitivity_excludes_nonphysical_points_instead_of_counting_stalls():
    row = {"motor": "m", "Ke": 0.00584, "R_mohm": 160.0, "Ke_rel_se": 0.02, "R_rel_se": 1.2}
    rep = sensitivity.report(row)
    assert rep["grid_points_simulated"] == 15
    assert rep["grid_points_excluded_nonphysical"] == 10
    assert rep["top_speed_kmh_min"] > 0.0
    assert all(r["top_speed_kmh"] is None for r in rep["rows"] if r["R_ohm"] <= 0)


def test_sensitivity_reports_actual_target_and_unreached_grid_points():
    row = {"motor": "m", "Ke": 0.00584, "R_mohm": 160.0, "Ke_rel_se": 0.02, "R_rel_se": 0.03}
    rep = sensitivity.report(row, target_speed_mps=20.5, mass_kg=2.0)
    assert rep["car"]["target_speed_mps"] == 20.5 and rep["car"]["mass_kg"] == 2.0
    assert rep["grid_points_reaching_target"] == 0
    assert rep["t_to_target_s_min"] is None
    assert "0 to 20.5 m/s" in sensitivity.to_markdown(rep)


def test_sensitivity_missing_standard_error_is_not_treated_as_zero():
    row = {"motor": "m", "Ke": 0.00584, "R_mohm": 160.0, "Ke_rel_se": 0.02}
    try:
        sensitivity.report(row)
    except ValueError as e:
        assert "both fit standard errors" in str(e)
    else:
        raise AssertionError("a missing uncertainty must not imply a fixed parameter")


def audit_row(motor="m", resid_mv=10.0, v_max=24.0, v_min=23.5, ke_se=0.01, r_se=0.02,
              err=1.0, corr=0.0, resid_max_mv=None, n_train=30, n_test=10):
    """A fit_results-shaped row, so the audit can be exercised without the dataset."""
    return {"motor": motor, "resid_rms_mv": resid_mv, "v_max": v_max, "v_min": v_min,
            "Ke_rel_se": ke_se, "R_rel_se": r_se, "err_speed_pct": err,
            "resid_corr_i": corr, "n_train": n_train, "n_test": n_test,
            "resid_max_mv": (None if resid_mv is None else 2.5 * resid_mv)
            if resid_max_mv is None else resid_max_mv}


def test_a_clean_group_passes_every_bar():
    g = audit.group(audit_row())
    assert g["passes"], g
    assert g["fails"] == [] and g["unmeasured"] == []


def test_a_scattered_group_names_the_bar_it_fails():
    g = audit.group(audit_row(resid_mv=900.0))
    assert not g["passes"]
    assert "plane residual" in g["fails"], g["fails"]


def test_the_residual_bar_is_relative_to_the_bus_voltage():
    """The same leftover is fine on a 32 V pack and a model error on a 4.2 V one."""
    high = audit.group(audit_row(resid_mv=120.0, v_max=32.0, v_min=31.0))
    low = audit.group(audit_row(resid_mv=120.0, v_max=4.2, v_min=4.1))
    assert high["passes"], high
    assert "plane residual" in low["fails"], low["fails"]


def test_a_missing_number_is_reported_not_assumed():
    g = audit.group(audit_row(resid_mv=None))
    assert not g["passes"]
    assert "plane residual" in g["unmeasured"], g["unmeasured"]


def test_the_funnel_only_loses_groups_and_matches_the_table():
    rows = [audit_row("clean"), audit_row("scattered", resid_mv=900.0),
            audit_row("unpinned", r_se=0.9)]
    fun = audit.funnel(rows)
    counts = [s["n"] for s in fun["steps"]]
    assert counts == sorted(counts, reverse=True), counts
    assert fun["usable"] == sum(1 for g in audit.table(rows) if g["passes"]) == 1
    assert fun["usable_motors"] == ["clean"], fun["usable_motors"]
    assert audit.funnel(rows, resid_bar=0.5)["usable"] == 2


def test_a_bar_that_does_not_separate_is_reported_as_such():
    rows = [audit_row("a", ke_se=0.01, err=1.0), audit_row("b", ke_se=0.5, err=1.0),
            audit_row("c", ke_se=0.01, err=20.0), audit_row("d", ke_se=0.5, err=20.0)]
    ev = {e["key"]: e for e in audit.evidence(rows)}
    assert not ev["Ke_rel_se"]["separates"], ev["Ke_rel_se"]
    md = audit.to_markdown(rows)
    assert "plane residual" in md and "Worst first" in md


def test_residual_shape_separates_scatter_from_a_missing_term():
    scatter = [audit_row("s%d" % k, corr=0.1) for k in range(5)]
    shape = audit.residual_shape(scatter)
    assert shape["structured_groups"] == 0, shape
    assert abs(shape["median_abs_corr_current"] - 0.1) < 1e-9
    assert shape["spiky_groups"] == 0
    # a residual that tracks current is a term the model is missing
    shaped = [audit_row("t%d" % k, corr=0.85) for k in range(3)]
    assert audit.residual_shape(shaped)["structured_groups"] == 3
    # one row dominating is a spike, not scatter
    spiky = [audit_row("u", resid_mv=100.0, resid_max_mv=900.0)]
    assert audit.residual_shape(spiky)["spiky_groups"] == 1


def test_residual_shape_compares_against_what_scatter_would_look_like():
    """max/rms of 2.5 is ordinary for 40 rows; the Gaussian expectation is the bar, not a guess."""
    shape = audit.residual_shape([audit_row("a"), audit_row("b")])
    assert 2.4 < shape["median_gaussian_max_over_rms"] < 2.9, shape["median_gaussian_max_over_rms"]
    assert abs(shape["median_max_over_rms"] - 2.5) < 1e-9


def test_residual_shape_is_reported_in_the_markdown():
    rows = [audit_row("clean"), audit_row("bad", resid_mv=900.0, corr=0.7)]
    md = audit.to_markdown(rows)
    assert "Why the rest fail" in md
    assert "0 of them exceed" in md or "1 of them exceed" in md


def _readme_table_rows(section_start, section_end):
    import os as _os
    root = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    with open(_os.path.join(root, "README.md")) as fh:
        text = fh.read()
    body = text[text.index(section_start):text.index(section_end)]
    return [l for l in body.splitlines() if l.startswith("|")][2:]


def _close(printed, actual):
    """The README rounds, so compare at the precision it prints."""
    printed = printed.replace("**", "").replace("%", "").replace(" A", "").strip()
    decimals = len(printed.split(".")[1]) if "." in printed else 0
    return abs(float(printed) - float(actual)) <= 0.505 * 10.0 ** (-decimals)


def test_the_readme_motor_table_matches_the_committed_fit():
    """Nine rows of numbers pasted by hand from fit_results.json, checked cell by cell."""
    import json as _json
    import os as _os
    root = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    with open(_os.path.join(root, "results", "fit_results.json")) as fh:
        rows = _json.load(fh)["rows"]
    by_motor = {r["motor"]: r for r in rows}
    checked = 0
    bad = []
    for line in _readme_table_rows("## Results, measured side", "Median held-out speed error"):
        cells = [c.strip() for c in line.strip("|").split("|")]
        name = cells[0]
        assert name in by_motor, "README lists a motor that is not in fit_results.json: %r" % name
        r = by_motor[name]
        for label, printed, actual in (
                ("kv label", cells[1], r["kv_label"]),
                ("R", cells[2], r["R_mohm"]),
                ("Ke", cells[3], r["Ke"]),
                ("fitted Kv", cells[4], r["kv_fit"]),
                ("speed error", cells[5], r["err_speed_pct"]),
                ("current error", cells[6], r["err_current_abs_a"])):
            checked += 1
            if not _close(printed, actual):
                bad.append("%s %s: README %s, code %.4f" % (name, label, printed, actual))
    assert checked >= 50, checked
    assert not bad, bad


def test_the_readme_headline_numbers_match_the_committed_summary():
    """The three numbers a reader quotes, plus the skip counts, from the files that produce them."""
    import json as _json
    import os as _os
    root = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    with open(_os.path.join(root, "results", "fit_results.json")) as fh:
        doc = _json.load(fh)
    summ, audit = doc["summary"], doc["audit"]
    text = open(_os.path.join(root, "README.md")).read()
    assert "The dataset holds 200 motors." in text
    assert "%d of them carry usable bench rows, and %d of those could be fitted" % (
        audit["considered"], audit["scored"]) in text, (audit["considered"], audit["scored"])
    sk = audit["skipped"]
    assert ("%d motors had too few usable rows" % sk["too_few_rows"]) in text
    assert ("%d had a single propeller" % sk["too_few_props"]) in text
    assert ("%d had no identifiable fit" % sk["no_identifiable_fit"]) in text
    assert "Median held-out speed error %.1f%%, 90th percentile %.1f%%." % (
        summ["median_err_speed_pct"], summ["p90_err_speed_pct"]) in text
    assert "**%.1f%%**" % summ["best_err_speed_pct"] in text
    assert "**%.1f%%**" % summ["worst_err_speed_pct"] in text
    # the skips and the scored groups account for the dataset, with nothing dropped unannounced
    assert sum(sk.values()) + audit["scored"] == 200, (sk, audit["scored"])


def test_the_gear_interval_is_where_the_target_is_reached():
    """A gear ratio that reaches the target is inside the interval, one that does not is outside."""
    from drivelab import gearing
    motor = {"Ke": 0.00584, "R_ohm": 0.160}
    scan = (1.0, 2.0, 3.0, 4.0, 6.0, 8.0)
    rep = gearing.reach(motor, 40.0, scan=scan)
    assert rep is not None, "the demo motor should reach 40 km/h"
    assert rep["gear_min"] <= 2.0 <= rep["gear_max"], rep
    assert rep["open_below"], "the 1.0 end is the edge of the scan, not of the feasible set"
    assert gearing._top(motor, rep["gear_min"]) >= 40.0 * 0.999, rep["gear_min"]
    assert gearing._top(motor, rep["gear_max"]) >= 40.0 * 0.999, rep["gear_max"]
    assert gearing._top(motor, rep["gear_max"] + 0.05) < 40.0, rep["gear_max"]
    assert rep["contiguous"], rep


def test_a_target_the_car_cannot_reach_returns_nothing_rather_than_a_guess():
    from drivelab import gearing
    motor = {"Ke": 0.00584, "R_ohm": 0.160}
    assert gearing.reach(motor, 400.0, scan=(1.0, 2.0, 3.0)) is None
    assert "No gear ratio" in gearing.to_markdown(None, "m")


def test_a_higher_target_narrows_the_interval():
    from drivelab import gearing
    motor = {"Ke": 0.00584, "R_ohm": 0.160}
    scan = (0.5, 1.0, 1.5, 2.0, 3.0, 4.0, 5.0, 6.0)
    easy = gearing.reach(motor, 30.0, scan=scan)
    hard = gearing.reach(motor, 50.0, scan=scan)
    assert easy and hard, (easy, hard)
    assert hard["gear_min"] > easy["gear_min"] and hard["gear_max"] < easy["gear_max"], (easy, hard)
    md = gearing.to_markdown(hard, "m")
    assert "gear ratio between" in md and "fastest this car goes" in md


def test_foldback_holds_the_winding_at_the_limit():
    # 30% grade, 6 kg, a 30 A limit against a 14.7 A continuous rating: the winding reaches the
    # limit either way, and only fold-back keeps it there instead of running past it
    m = {"Ke": 0.00584, "R_ohm": 0.160}
    kw = dict(battery_v=7.4, gear_ratio=8.0, wheel_radius_m=0.035, mass_kg=6.0,
              current_limit_a=30.0, t_end=120.0, grade_pct=30.0,
              thermal={"rth_k_per_w": 2.0, "cth_j_per_k": 8.0, "t_amb_c": 25.0, "t_max_c": 120.0})
    plain = vehicle.simulate(m, **kw)
    held = vehicle.simulate(m, **kw, foldback=True)
    assert plain["winding_temp_c_max"] > 125.0, plain["winding_temp_c_max"]
    assert held["foldback_at_s"] is not None, held["foldback_at_s"]
    assert abs(held["foldback_at_s"] - plain["overheat_at_s"]) < 0.05, (
        held["foldback_at_s"], plain["overheat_at_s"])
    # the clamp is applied at the step after the crossing, so the peak is one step above the limit
    assert held["winding_temp_c_max"] <= 120.0 + 0.01, held["winding_temp_c_max"]
    assert abs(held["current_after_foldback_a"] - held["continuous_current_a"]) < 1e-9
    assert held["current_at_top_speed_a"] <= held["continuous_current_a"] + 1e-9


def test_foldback_changes_the_answer_when_it_binds():
    # the same motor and hill: unfolded it "climbs" at 10.6 km/h on a winding at 130 C, folded it
    # peaks at 12.6 km/h, then the clamp to 14.7 A is under what the 30% grade needs and it stalls
    m = {"Ke": 0.00584, "R_ohm": 0.160}
    kw = dict(battery_v=7.4, gear_ratio=8.0, wheel_radius_m=0.035, mass_kg=6.0,
              current_limit_a=30.0, t_end=120.0, grade_pct=30.0,
              thermal={"rth_k_per_w": 2.0, "cth_j_per_k": 8.0, "t_amb_c": 25.0, "t_max_c": 120.0})
    plain = vehicle.simulate(m, **kw)
    held = vehicle.simulate(m, **kw, foldback=True)
    assert plain["simulated_top_speed_kmh"] > 5.0, plain["simulated_top_speed_kmh"]
    assert held["stalled"] and held["simulated_top_speed_kmh"] < 0.1, held["simulated_top_speed_kmh"]
    assert held["peak_speed_kmh"] > 5.0, held["peak_speed_kmh"]
    # below the grade where the rating binds, the two runs are identical
    gentle = dict(kw, grade_pct=20.0)
    a = vehicle.simulate(m, **gentle)
    b = vehicle.simulate(m, **gentle, foldback=True)
    assert a["overheat_at_s"] is None and b["foldback_at_s"] is None
    assert abs(a["simulated_top_speed_kmh"] - b["simulated_top_speed_kmh"]) < 1e-9


def test_foldback_without_thermal_changes_nothing():
    # no winding model, nothing to fold back to: the flag must not quietly cap a cold run
    m = {"Ke": 0.006, "R_ohm": 0.05}
    kw = dict(battery_v=7.4, gear_ratio=8.0, wheel_radius_m=0.035, mass_kg=1.2,
              current_limit_a=25.0, t_end=30.0, grade_pct=10.0)
    a = vehicle.simulate(m, **kw)
    b = vehicle.simulate(m, **kw, foldback=True)
    assert "foldback" not in b and "overheat_at_s" not in b, sorted(b)
    assert abs(a["simulated_top_speed_mps"] - b["simulated_top_speed_mps"]) < 1e-12


def test_the_duty_uses_the_hot_rating_not_the_cold_one():
    # the winding that reaches the limit has the resistance at that temperature, so the duty that
    # holds is the one against the hot continuous current; the cold one is an upper bound
    rows = [{"motor": "m", "kv_label": "1600", "R_mohm": 160.0, "err_speed_pct": 1.0}]
    tbl = thermal.table(rows, peak_a=30.0)
    row = tbl[0]
    cold, hot = row["i_cont_cold_a"], row["i_cont_hot_a"]
    assert hot < cold, (hot, cold)
    assert abs(row["duty_at_peak"] - thermal.duty_cycle(30.0, hot)) < 1e-12
    assert abs(row["duty_at_peak_cold"] - thermal.duty_cycle(30.0, cold)) < 1e-12
    assert row["duty_at_peak"] < row["duty_at_peak_cold"], row
    md = thermal.to_markdown(tbl, 2.0, 25.0, 120.0, peak_a=30.0)
    assert "hot R" in md and "cold R" in md, md


def test_the_thermal_transcript_has_no_stray_percent():
    # the CLI printed "0.4%%" for a long time because of a format-string escape
    import subprocess, sys, os
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = subprocess.run([sys.executable, "-m", "drivelab", "thermal", "--peak", "30"],
                         cwd=root, capture_output=True, text=True).stdout
    assert "%%" not in out, [l for l in out.splitlines() if "%%" in l]
    assert "Copper gains 0.4% per degree" in out


def test_the_readme_grade_tables_match_the_committed_sweep():
    """Both grade tables are hand-pasted numbers; check them against results/grade_sweep.json."""
    import json, re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "results", "grade_sweep.json")) as fh:
        rep = json.load(fh)
    by = {r["grade_pct"]: r for r in rep["rows"]}
    text = open(os.path.join(root, "README.md")).read()

    def rows_after(header):
        start = text.index(header)
        block = text[start:].split("\n\n")[0]
        lines = [l for l in block.splitlines() if l.startswith("|")]
        return [l for l in lines[2:]]

    bad = []
    for line in rows_after("| road grade | current at top speed | winding after 120 s |"):
        cells = [c.strip() for c in line.strip("|").split("|")]
        grade = float(cells[0].rstrip("%"))
        r = by[grade]
        if abs(float(cells[1].split()[0]) - r["current_at_top_speed_a"]) > 0.05:
            bad.append((grade, "current", cells[1], r["current_at_top_speed_a"]))
        if abs(float(cells[2].split()[0]) - r["winding_end_c"]) > 0.05:
            bad.append((grade, "winding", cells[2], r["winding_end_c"]))
        want = "no" if r["overheat_at_s"] is None else "%.1f s" % r["overheat_at_s"]
        if cells[3] != want:
            bad.append((grade, "overheat", cells[3], want))

    for line in rows_after("| road grade | without fold-back: top speed |"):
        cells = [c.strip() for c in line.strip("|").split("|")]
        grade = float(cells[0].rstrip("%"))
        r = by[grade]
        pairs = [(1, "top_speed_kmh", cells[1]), (2, "winding_end_c", cells[2]),
                 (3, "fold_peak_speed_kmh", cells[3]), (4, "fold_top_speed_kmh", cells[4]),
                 (5, "fold_winding_max_c", cells[5])]
        for idx, key, cell in pairs:
            if abs(float(cell.split()[0]) - r[key]) > 0.05:
                bad.append((grade, key, cell, r[key]))
        if r["fold_stalled"] and "stalled" not in cells[4]:
            bad.append((grade, "stalled flag missing", cells[4], r["fold_top_speed_kmh"]))
    assert not bad, bad



def test_foldback_response_time_is_what_lets_the_winding_overshoot():
    """A clamp that takes time to act lets the winding past the limit; the instantaneous one does not."""
    import json as _json
    import os as _os
    root = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    with open(_os.path.join(root, "results", "fit_results.json")) as fh:
        best = _json.load(fh)["rows"][0]
    m = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    kw = dict(battery_v=16.8, gear_ratio=8.0, wheel_radius_m=0.035, mass_kg=6.0,
              current_limit_a=30.0, target_speed_mps=20.0, t_end=120.0, grade_pct=30.0,
              thermal={"rth_k_per_w": 2.0, "cth_j_per_k": 8.0, "t_amb_c": 25.0, "t_max_c": 120.0},
              foldback=True)
    fast = vehicle.simulate(m, **kw)
    slow = vehicle.simulate(m, **kw, foldback_tau_s=2.0)
    assert abs(fast["winding_temp_c_max"] - 120.0) < 0.01, fast["winding_temp_c_max"]
    assert slow["winding_temp_c_max"] > 125.0, slow["winding_temp_c_max"]
    assert abs(slow["current_after_foldback_a"] - fast["current_after_foldback_a"]) < 1e-6
    assert slow["winding_temp_c_end"] < slow["winding_temp_c_max"]


def _readme_car(thermal_dict, t_end):
    """The README's 6 kg, 30% grade, 30 A run on the best-fitting motor."""
    import json
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    best = json.load(open(os.path.join(root, "results", "fit_results.json")))["rows"][0]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    return vehicle.simulate(motor, battery_v=7.4, gear_ratio=8.0, wheel_radius_m=0.035,
                            mass_kg=6.0, current_limit_a=30.0, grade_pct=30.0, t_end=t_end,
                            thermal=thermal_dict, target_speed_mps=20.0)


def test_the_case_is_a_second_node_only_when_asked_for():
    """Zeros on both new keys must give the single lump back, to the last digit."""
    lump = {"rth_k_per_w": 2.0, "cth_j_per_k": 8.0, "t_amb_c": 25.0, "t_max_c": 120.0}
    with_zeros = dict(lump, rth_wc_k_per_w=0.0, cth_case_j_per_k=0.0)
    a = _readme_car(lump, 120)
    b = _readme_car(with_zeros, 120)
    assert a == b
    assert a["thermal_nodes"] == "winding" and "case_temp_c_end" not in a
    assert abs(a["winding_temp_c_end"] - 130.3) < 0.05, a["winding_temp_c_end"]


def test_the_case_changes_when_the_limit_arrives_not_where():
    """Same total path, so the same continuous rating and the same destination."""
    lump = {"rth_k_per_w": 2.0, "cth_j_per_k": 8.0, "t_amb_c": 25.0, "t_max_c": 120.0}
    split = {"rth_k_per_w": 1.5, "cth_j_per_k": 8.0, "rth_wc_k_per_w": 0.5,
             "cth_case_j_per_k": 40.0, "t_amb_c": 25.0, "t_max_c": 120.0}
    a = _readme_car(lump, 300)
    b = _readme_car(split, 300)
    assert abs(a["continuous_current_a"] - b["continuous_current_a"]) < 1e-9
    assert abs(a["continuous_current_a"] - 14.69) < 0.01, a["continuous_current_a"]
    assert abs(a["overheat_at_s"] - 48.6) < 0.1, a["overheat_at_s"]
    assert abs(b["overheat_at_s"] - 205.6) < 0.2, b["overheat_at_s"]
    # the case holds heat, so at a fixed time the winding is still behind where the lump put it
    assert b["winding_temp_c_end"] < a["winding_temp_c_end"] - 3.0
    assert b["case_temp_c_end"] < b["winding_temp_c_end"] - 20.0


def test_the_winding_leads_the_case_by_tens_of_degrees():
    """A gap the single lump cannot show, and the number a mount would see."""
    split = {"rth_k_per_w": 1.0, "cth_j_per_k": 8.0, "rth_wc_k_per_w": 1.0,
             "cth_case_j_per_k": 40.0, "t_amb_c": 25.0, "t_max_c": 120.0}
    r = _readme_car(split, 120)
    gaps = [pt["tw"] - pt["tc"] for pt in r["trace"] if "tc" in pt]
    assert min(gaps) > 0.0, min(gaps)
    assert max(gaps) > 40.0, max(gaps)
    assert abs(r["case_temp_c_max"] - 69.3) < 0.3, r["case_temp_c_max"]


def test_two_nodes_settle_where_one_lump_does():
    """Constant power, long enough: the rise is the whole path, times the power."""
    t_w = t_c = 25.0
    p = 10.0 * 10.0 * 0.1
    for _ in range(4000):
        t_w, t_c = thermal.two_node_advance(
            t_w, t_c, p, 1.0, rth_case_to_amb_k_per_w=1.5, cth_winding_j_per_k=8.0,
            rth_winding_to_case_k_per_w=0.5, cth_case_j_per_k=40.0, t_amb_c=25.0)
    expected = 25.0 + p * thermal.path_resistance_k_per_w(1.5, 0.5)
    assert abs(t_w - expected) < 0.5, (t_w, expected)
    assert abs(t_c - (25.0 + p * 1.5)) < 0.5, t_c


def test_the_layout_block_lists_every_module_and_tool():
    """Two tools existed and were used in the reproduce block without a line in the layout."""
    import os
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    text = open(os.path.join(root, "README.md")).read()
    block = text.split("## Layout", 1)[1].split("```", 2)[1]
    missing = []
    for sub in ("drivelab", "tools"):
        for name in sorted(os.listdir(os.path.join(root, sub))):
            if not name.endswith(".py") or name == "__init__.py":
                continue
            if sub + "/" + name not in block:
                missing.append(sub + "/" + name)
    assert not missing, missing


def test_a_sagging_pack_is_a_different_limit_from_a_hot_winding():
    """The hold current is fixed by the hill; the pack decides whether the volts are there."""
    import json
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    best = json.load(open(os.path.join(root, "results", "fit_results.json")))["rows"][0]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0, "vmax": 11.1 / 3 ** 0.5}
    rep = vehicle.hold_sag(motor, battery_v=11.1, gear_ratio=6.0, wheel_radius_m=0.035,
                           mass_kg=6.0, grade_pct=30.0)
    currents = {round(r["current_a"], 2) for r in rep["rows"]}
    assert len(currents) == 1, currents          # the hill sets the current, not the pack
    assert rep["rows"][0]["can_hold"] is True and rep["rows"][-1]["can_hold"] is False, rep["rows"]
    broke = [r for r in rep["rows"] if not r["can_hold"]][0]
    assert 0.12 < broke["pack_ohm"] < 0.20, broke["pack_ohm"]
    th = vehicle.hold(motor, battery_v=11.1, gear_ratio=6.0, wheel_radius_m=0.035, mass_kg=6.0,
                      grade_pct=30.0, current_limit_a=30.0)
    assert th["can_hold"] is True and th["hold_time_s"] is not None, th


def test_the_readme_hold_sag_block_is_the_commands_own_output():
    import subprocess
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = subprocess.run([sys.executable, "-m", "drivelab", "hold-sag", "--fit",
                          "results/fit_results.json", "--grade", "30", "--mass", "6"],
                         cwd=root, capture_output=True, text=True, check=True).stdout
    text = open(os.path.join(root, "README.md")).read()
    assert "```\n" + out.rstrip("\n") + "\n```" in text


def test_the_voltage_offset_the_car_leaves_out_is_priced():
    """V0 is the fit's third number and the car does not use it; the size of that choice is measured."""
    import json
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    rows = json.load(open(os.path.join(root, "results", "fit_results.json")))["rows"]
    rep = vehicle.v0_effect(rows, limit=3)
    assert rep["motors"] == len(rows), rep["motors"]
    assert 5 <= rep["over_1pct"] <= 40, rep["over_1pct"]
    worst = rep["rows"][0]
    assert abs(worst["top_change_pct"]) > 30.0, worst
    neg = [r for r in rep["all_rows"] if r["v0_v"] < -4.0]
    assert neg and all(r["top_change_pct"] > 0 for r in neg), \
        [(r["v0_v"], r["top_change_pct"]) for r in neg[:3]]


def test_the_readme_v0_block_is_the_commands_own_output():
    import subprocess
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = subprocess.run([sys.executable, "-m", "drivelab", "v0", "--fit", "results/fit_results.json"],
                         cwd=root, capture_output=True, text=True, check=True).stdout
    text = open(os.path.join(root, "README.md")).read()
    assert "```\n" + out.rstrip("\n") + "\n```" in text


def test_the_launch_is_traction_limited_for_most_of_it():
    """The cap holds for 1.160 s of the 1.342 s to 10 m/s, and lets go at 33.16 km/h."""
    import json
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    best = json.load(open(os.path.join(root, "results", "fit_results.json")))["rows"][0]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    rows = vehicle.launch(motor, battery_v=11.1, gear_ratio=6.0, wheel_radius_m=0.035,
                          mass_kg=1.2, current_limit_a=30.0, target_speed_mps=10.0)
    base = [r for r in rows if abs(r["traction_mu"] - 0.9) < 1e-9][0]
    assert abs(base["zero_to_target_s"] - 1.342) < 0.01, base
    assert abs(base["traction_limited_time_s"] - 1.160) < 0.01, base
    assert abs(base["traction_release_speed_kmh"] - 33.16) < 0.05, base
    assert base["traction_limited_time_s"] > 0.8 * base["zero_to_target_s"], base
    speeds = [r["traction_release_speed_kmh"] for r in rows]
    times = [r["zero_to_target_s"] for r in rows]
    assert max(speeds) - min(speeds) < 3.5, speeds
    assert (max(times) - min(times)) / min(times) > 0.4, times


def test_traction_limited_at_start_is_the_first_step_not_the_last():
    """The flag used to be read from the loop's last iteration and said False on a stuck launch."""
    import json
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    best = json.load(open(os.path.join(root, "results", "fit_results.json")))["rows"][0]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    res = vehicle.simulate(motor, battery_v=11.1, gear_ratio=6.0, wheel_radius_m=0.035,
                           mass_kg=1.2, current_limit_a=30.0, target_speed_mps=10.0)
    assert res["traction_limited_at_start"] is True, res["traction_limited_at_start"]
    assert res["traction_limited_time_s"] > 1.0, res["traction_limited_time_s"]


def test_the_assumption_sweep_finds_the_levers_it_claims():
    """Top speed must be insensitive and the launch traction-limited, or the README is wrong."""
    import json
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    best = json.load(open(os.path.join(root, "results", "fit_results.json")))["rows"][0]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    base = {"battery_v": 11.1, "gear_ratio": 6.0, "wheel_radius_m": 0.035, "mass_kg": 1.2,
            "current_limit_a": 30.0, "target_speed_mps": 10.0, "crr": 0.02, "cd": 0.9,
            "area_m2": 0.05, "drivetrain_eff": 0.9, "traction_mu": 0.9}
    rep = vehicle.assumption_sweep(motor, base)
    rows = rep["rows"]
    assert abs(rep["reference_top_kmh"] - 37.83) < 0.05, rep["reference_top_kmh"]
    assert abs(rep["reference_t10_s"] - 1.342) < 0.01, rep["reference_t10_s"]
    # no vehicle assumption moves the top speed by more than 1.5%
    assert max(abs(r["top_delta_pct"]) for r in rows) < 1.5, [
        (r["assumption"], r["top_delta_pct"]) for r in rows]
    # and the launch is traction-limited: mu is the biggest lever on 0-10 by a wide margin
    worst = max((r for r in rows if r["t10_delta_pct"] is not None),
                key=lambda r: abs(r["t10_delta_pct"]))
    assert worst["assumption"] == "traction_mu", worst
    assert abs(worst["t10_delta_pct"]) > 20.0, worst["t10_delta_pct"]


def test_the_readme_carries_the_assumption_table_verbatim():
    import json
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    best = json.load(open(os.path.join(root, "results", "fit_results.json")))["rows"][0]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    base = {"battery_v": 11.1, "gear_ratio": 6.0, "wheel_radius_m": 0.035, "mass_kg": 1.2,
            "current_limit_a": 30.0, "target_speed_mps": 10.0, "crr": 0.02, "cd": 0.9,
            "area_m2": 0.05, "drivetrain_eff": 0.9, "traction_mu": 0.9}
    md = vehicle.assumption_markdown(vehicle.assumption_sweep(motor, base))
    text = open(os.path.join(root, "README.md")).read()
    assert md in text


def test_rotating_inertia_costs_the_launch_and_not_the_top_speed():
    """The point mass leaves out the energy that spins the rotor and wheels up.

    Referred to the wheel axle the rotor is geared up by the square of the gear ratio, so the term is
    not small at a car's gear ratio, and it must cost launch time while leaving the top speed alone.
    """
    import json
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    best = json.load(open(os.path.join(root, "results", "fit_results.json")))["rows"][0]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    base = dict(battery_v=11.1, gear_ratio=6.0, wheel_radius_m=0.035, mass_kg=1.2,
                current_limit_a=30.0, target_speed_mps=10.0, t_end=20.0)
    clean = vehicle.simulate(motor, **base)
    # the default is a point mass: nothing added, nothing changed
    assert clean["inertia_mass_kg"] == 0.0, clean["inertia_mass_kg"]
    assert clean["effective_mass_kg"] == 1.2, clean["effective_mass_kg"]
    rotor = vehicle.simulate(motor, rotor_inertia_kgm2=4e-6, **base)
    # the rotor is referred to the wheel axle through gear^2 / r^2, and that is the mass it acts like
    want = 6.0 ** 2 * 4e-6 / 0.035 ** 2
    assert abs(rotor["inertia_mass_kg"] - want) < 1e-9, (rotor["inertia_mass_kg"], want)
    assert abs(rotor["effective_mass_kg"] - (1.2 + want)) < 1e-9, rotor["effective_mass_kg"]
    # top speed is a steady state, so it cannot move; the launch pays for the inertia
    assert abs(rotor["simulated_top_speed_kmh"] - clean["simulated_top_speed_kmh"]) < 0.01, (
        rotor["simulated_top_speed_kmh"], clean["simulated_top_speed_kmh"])
    assert rotor["simulated_0_to_target_s"] > clean["simulated_0_to_target_s"], (
        rotor["simulated_0_to_target_s"], clean["simulated_0_to_target_s"])
    assert abs(rotor["simulated_0_to_target_s"] - 1.47) < 0.02, rotor["simulated_0_to_target_s"]


def test_the_readme_carries_the_inertia_table_verbatim():
    import json
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    best = json.load(open(os.path.join(root, "results", "fit_results.json")))["rows"][0]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    base = {"battery_v": 11.1, "gear_ratio": 6.0, "wheel_radius_m": 0.035, "mass_kg": 1.2,
            "current_limit_a": 30.0, "target_speed_mps": 10.0, "crr": 0.02, "cd": 0.9,
            "area_m2": 0.05, "drivetrain_eff": 0.9, "traction_mu": 0.9}
    md = vehicle.inertia_markdown(vehicle.inertia_sweep(motor, base))
    text = open(os.path.join(root, "README.md")).read()
    assert md in text


def test_the_hold_time_is_a_function_of_a_thermal_path_nobody_measured():
    """The 21 s is one cell of a nine-cell table, and the two constants are assumptions."""
    import json
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    best = json.load(open(os.path.join(root, "results", "fit_results.json")))["rows"][0]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0, "vmax": 11.1 / 3 ** 0.5}
    grid = {}
    for rth in (1.0, 2.0, 4.0):
        for cth in (4.0, 8.0, 16.0):
            rep = vehicle.hold(motor, battery_v=11.1, gear_ratio=6.0, wheel_radius_m=0.035,
                               mass_kg=6.0, grade_pct=30.0,
                               thermal={"rth_k_per_w": rth, "cth_j_per_k": cth})
            grid[(rth, cth)] = rep["hold_time_s"]
    # the capacity enters the closed form linearly, so doubling it doubles the time
    assert abs(grid[(2.0, 8.0)] - 21.0) < 1.0, grid[(2.0, 8.0)]
    assert abs(grid[(2.0, 16.0)] / grid[(2.0, 8.0)] - 2.0) < 0.05
    # and a good enough path never reaches the limit at all
    assert grid[(1.0, 4.0)] is None and grid[(1.0, 16.0)] is None
    # the README has to carry the whole table, not the one cell
    text = open(os.path.join(root, "README.md")).read()
    for line in ("| 1 | forever | forever | forever |",
                 "| 2 | 11 s | 21 s | 43 s |",
                 "| 4 | 7 s | 15 s | 29 s |"):
        assert line in text, line


def test_holding_still_is_sized_by_the_continuous_rating():
    """A car that can hold a hill on the current limit can still cook its winding doing it."""
    import json
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    best = json.load(open(os.path.join(root, "results", "fit_results.json")))["rows"][0]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0, "vmax": 11.1 / 3 ** 0.5}
    rows = [vehicle.hold(motor, battery_v=11.1, gear_ratio=6.0, wheel_radius_m=0.035,
                         mass_kg=6.0, grade_pct=g) for g in (0.0, 20.0, 30.0, 40.0)]
    flat, twenty, thirty, forty = rows
    assert abs(flat["current_a"] - 1.31) < 0.02, flat["current_a"]
    assert abs(twenty["current_a"] - 14.10) < 0.02 and twenty["hold_time_s"] is None, twenty
    assert abs(thirty["current_a"] - 20.03) < 0.02, thirty["current_a"]
    assert abs(thirty["hold_time_s"] - 21.0) < 1.0, thirty["hold_time_s"]
    assert abs(forty["hold_time_s"] - 10.0) < 1.0, forty["hold_time_s"]
    # inside the drive's limit and outside the winding's rating is the case that matters
    assert forty["within_current_limit"] and forty["current_a"] > forty["continuous_a"]
    md = vehicle.hold_markdown(rows)
    assert "sized by the continuous rating" in md, md


def test_the_page_carries_the_rotor_inertia_term_it_documents():
    """The README says the page has the inertia term; the page and the parity grid have to agree."""
    import os
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    page = open(os.path.join(root, "demo", "index.html"), encoding="utf-8").read()
    assert "p.gear * p.gear * p.ri / (p.wheel * p.wheel)" in page, "the page lost the inertia term"
    assert 'id="ri"' in page, "the rotor-inertia slider is gone"
    assert "rotor inertia" in page
    parity = open(os.path.join(root, "tools", "parity_check.py"), encoding="utf-8").read()
    assert "4e-6" in parity and "8e-6" in parity, "no parity case has a rotor in it"


def test_the_page_carries_the_device_drop_the_esc_section_prices():
    """The page has the third loss as a slider, and the two places that compute it have to agree.

    The esc-loss section prices a constant device drop at 6.1% of the top speed, which is the
    largest of the drive's three losses, and the page ran a bridge with no drop at all until this
    existed. Both numbers are quoted in the README, so both are held here.
    """
    import os
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    page = open(os.path.join(root, "demo", "index.html"), encoding="utf-8").read()
    assert "(p.drop || 0)" in page, "the page lost the device drop from its voltage equation"
    assert 'id="drop"' in page, "the device-drop slider is gone"
    assert "device drop" in page
    parity = open(os.path.join(root, "tools", "parity_check.py"), encoding="utf-8").read()
    assert "0.7), " not in parity and "1.4), " not in parity  # the cases carry it, the prose does not
    assert "1.0, 0.7)" in parity and "1.0, 1.4)" in parity, "no parity case has a drop in it"
    readme = open(os.path.join(root, "README.md"), encoding="utf-8").read()
    assert "35.53 km/h against 35.54" in readme, "the page's drop row is not quoted beside esc-loss"
    assert "33.22 against 33.24" in readme, "the 1.4 V drop row is not quoted beside esc-loss"


def test_the_page_reports_the_share_of_the_launch_the_tyre_is_in_charge_of():
    """The card has to be in the page, and the README has to quote the number it shows."""
    import os
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    page = open(os.path.join(root, "demo", "index.html"), encoding="utf-8").read()
    assert "tTraction" in page and 'id="trac"' in page, "the traction card is gone from the page"
    readme = open(os.path.join(root, "README.md"), encoding="utf-8").read()
    assert "fifth card" in readme and "87%" in readme and "1.160 s of 1.342 s" in readme, \
        "the README does not quote the card and the package's split"
    # and the number in the card is the package's own traction-limited time over its 0-10 time
    import json
    best = json.load(open(os.path.join(root, "results", "fit_results.json")))["rows"][0]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    res = vehicle.simulate(motor, battery_v=11.1, gear_ratio=6.0, wheel_radius_m=0.035,
                           mass_kg=1.2, current_limit_a=30.0, target_speed_mps=10.0)
    share = 100.0 * res["traction_limited_time_s"] / res["simulated_0_to_target_s"]
    assert abs(share - 86.0) < 1.0, share


def test_the_readme_quotes_the_parity_numbers_the_script_prints():
    """The two models' agreement is quoted by hand in the README; the script is the source of it."""
    import os
    import re
    import shutil
    import subprocess
    import sys
    if shutil.which("node") is None:
        print("     (node not on PATH: parity numbers not checked)")
        return
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    res = subprocess.run([sys.executable, os.path.join(root, "tools", "parity_check.py")],
                         capture_output=True, text=True, cwd=root)
    assert res.returncode == 0, (res.stdout or "")[-600:] + (res.stderr or "")[-600:]
    m = re.search(r"Worst top-speed difference ([0-9.]+)%, worst 0-10 m/s difference ([0-9.]+)%",
                  res.stdout)
    assert m, res.stdout[-400:]
    text = open(os.path.join(root, "README.md")).read()
    for pct in m.groups():
        assert pct + "%" in text, pct
    assert "on eighteen cars" in text


def test_every_image_here_has_a_command_that_writes_it():
    """A figure nobody can rebuild is a picture, not a result.

    The demo screenshot sat a day behind the page it shows, because nothing tied it to a command.
    Every image in results/ and every image the README displays now has to be named by a builder in
    the reproduce block, or be a hand-drawn SVG that says it is one.
    """
    import os
    import re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    text = open(os.path.join(root, "README.md")).read()
    block = text.split("## Reproduce it", 1)[1].split("```", 2)[1]
    builders = {
        "audit.png": "tools/make_figures.py",
        "error_landscape.png": "tools/make_figures.py",
        "gear_map.png": "tools/make_figures.py",
        "gear_sweep.gif": "tools/make_figures.py",
        "thermal_derating.png": "tools/make_figures.py",
        "validation.png": "tools/make_figures.py",
        "fit_plot.png": "python3 -m drivelab fit",
        "vehicle_plot.png": "python3 -m drivelab sim",
        "thermal_sim.png": "python3 -m drivelab sim",
        "demo_screenshot.png": "tools/make_screenshot.py",
    }
    shown = sorted(set(re.findall(r'src="((?:results|docs)/[^"]+)"', text)))
    assert shown, "the README shows no local images"
    for rel in shown:
        path = os.path.join(root, rel)
        assert os.path.exists(path), rel
        name = os.path.basename(rel)
        if rel.startswith("docs/"):
            assert open(path, encoding="utf-8").read(400).lstrip().startswith("<svg"), rel
            continue
        assert name in builders, "%s has no builder in this test" % name
        assert builders[name] in block, "%s is built by %r, which the reproduce block does not run" % (name, builders[name])
    # and nothing under results/ may be an image without a documented way to make it
    for name in sorted(os.listdir(os.path.join(root, "results"))):
        if not name.endswith((".png", ".gif")):
            continue
        assert name in builders, "%s is committed with no builder" % name
        assert builders[name] in block, name


def test_the_page_and_the_package_run_the_same_model():
    """The page carries its own copy of the vehicle model; it has to be the same one.

    tools/parity_check.py runs the page's simulate() in node against vehicle.simulate on eight
    cars. Skipped when node is not installed, because the rest of this suite needs nothing.
    """
    import shutil
    import subprocess
    import sys
    if shutil.which("node") is None:
        print("     (node not on PATH: page parity not checked)")
        return
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    res = subprocess.run([sys.executable, os.path.join(root, "tools", "parity_check.py")],
                         capture_output=True, text=True, cwd=root)
    assert res.returncode == 0, (res.stdout or "")[-600:] + (res.stderr or "")[-600:]
    assert "Worst top-speed difference" in res.stdout


def test_the_readme_states_the_number_of_tests_it_actually_has():
    """The reproduce block quotes a count; adding a test without editing it is the easy drift."""
    import os
    import re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    source = open(os.path.join(root, "tests", "test_drivelab.py")).read()
    count = len(re.findall(r"^def test_", source, flags=re.MULTILINE))
    text = open(os.path.join(root, "README.md")).read()
    assert "every test_* function in the file runs, %d of them" % count in text, count

def test_the_integrator_holds_the_winding_under_a_limit_the_latch_sits_on():
    """A response time overshoots the limit; an integrator on the error does not."""
    motor = {"Ke": 0.006, "R_ohm": 0.08}
    th = {"rth_k_per_w": 2.0, "cth_j_per_k": 8.0, "t_amb_c": 25.0, "t_max_c": 120.0}
    car = dict(battery_v=11.1, gear_ratio=6.0, wheel_radius_m=0.035, mass_kg=6.0,
               current_limit_a=30.0, target_speed_mps=10.0, t_end=120.0, grade_pct=30.0,
               thermal=th)
    rep = vehicle.foldback_compare(motor, **car)
    by = {r["case"]: r for r in rep["rows"]}
    latch = by["latched clamp"]
    tau = by["clamp, 2 s response"]
    integ = by["integrator, 20 A/(K s)"]
    assert abs(latch["peak_winding_c"] - 120.0) < 0.5, latch
    assert tau["peak_winding_c"] > latch["peak_winding_c"] + 1.0, tau
    assert integ["peak_winding_c"] <= 120.0, integ
    assert integ["engages_at_s"] < latch["engages_at_s"], (integ, latch)
    # every protection settles at the same continuous rating: it is set by the thermal path
    finals = [r["final_current_a"] for r in rep["rows"]]
    assert max(finals) - min(finals) < 0.2, finals


def test_unit_spread_moves_the_numbers_inside_the_tolerance():
    """Every unit is inside the stated tolerance, and the distribution brackets the nominal run."""
    motor = {"Ke": 0.006, "R_ohm": 0.08}
    rep = vehicle.spread(motor, n=40, seed=3, **dict(sensitivity.DEMO))
    assert len(rep["rows"]) == 40
    assert all(abs(r["r_factor"] - 1.0) <= rep["r_pct"] + 1e-12 for r in rep["rows"])
    assert all(abs(r["ke_factor"] - 1.0) <= rep["ke_pct"] + 1e-12 for r in rep["rows"])
    assert rep["top_kmh"]["p5"] <= rep["top_kmh"]["median"] <= rep["top_kmh"]["p95"]
    assert rep["top_kmh"]["p5"] < rep["nominal_top_kmh"] < rep["top_kmh"]["p95"]
    assert rep["miss_target"] + len([r for r in rep["rows"] if r["t10_s"] is not None]) == 40


def test_the_readme_foldback_table_is_the_commands_own_output():
    import subprocess
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = subprocess.run([sys.executable, "-m", "drivelab", "foldback", "--fit",
                          "results/fit_results.json"],
                         cwd=root, capture_output=True, text=True, check=True).stdout
    text = open(os.path.join(root, "README.md")).read()
    assert "```\n" + out.rstrip("\n") + "\n```" in text


def test_the_readme_spread_table_is_the_commands_own_output():
    import subprocess
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = subprocess.run([sys.executable, "-m", "drivelab", "spread", "--fit",
                          "results/fit_results.json"],
                         cwd=root, capture_output=True, text=True, check=True).stdout
    text = open(os.path.join(root, "README.md")).read()
    assert "```\n" + out.rstrip("\n") + "\n```" in text


def test_the_readme_esc_table_is_the_commands_own_output():
    import subprocess
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = subprocess.run([sys.executable, "-m", "drivelab", "esc-loss", "--fit",
                          "results/fit_results.json"],
                         cwd=root, capture_output=True, text=True, check=True).stdout
    text = open(os.path.join(root, "README.md")).read()
    assert "```\n" + out.rstrip("\n") + "\n```" in text



def test_the_readme_pick_block_is_the_commands_own_output():
    import json as _json
    import os as _os
    from drivelab import pick
    root = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    rows = _json.load(open(_os.path.join(root, "results", "fit_results.json")))["rows"]
    rep = pick.pick(rows, 60.0, 2.0)
    text = pick.to_markdown(rep, show=6)
    readme = open(_os.path.join(root, "README.md")).read()
    assert text in readme, "the pick block in the README is not what the code prints"


def test_pick_ranks_by_the_fit_and_counts_what_reaches():
    import json as _json
    import os as _os
    from drivelab import gearing, pick
    root = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    rows = _json.load(open(_os.path.join(root, "results", "fit_results.json")))["rows"]
    rep = pick.pick(rows, 60.0, 2.0)
    # the count is not taken on trust: it is the number of rows whose simulated speed is over target
    manual = sum(1 for r in rows
                 if gearing._top({"Ke": r["Ke"], "R_ohm": r["R_mohm"] / 1000.0}, 2.0) >= 60.0)
    assert rep["n_reach"] == manual, (rep["n_reach"], manual)
    reaching = [r for r in rep["rows"] if r["reaches"]]
    errs = [r["err_speed_pct"] for r in reaching]
    assert errs == sorted(errs), "rows that reach the target are not ordered by their fit error"
    assert all(not r["reaches"] for r in rep["rows"][len(reaching):]), \
        "a row that reaches the target is listed after one that does not"


def test_pick_uses_the_same_audit_verdict_as_the_demo_page():
    # the command and the page used to disagree about which motors are usable: the command had a 30%
    # held-out bar, the page had the audit's bars. This holds them to one verdict.
    import json as _json
    import os as _os
    from drivelab import audit as _audit, pick
    root = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    rows = _json.load(open(_os.path.join(root, "results", "fit_results.json")))["rows"]
    rep = pick.pick(rows, 60.0, 2.0)
    by_motor = {r["motor"]: r for r in rep["rows"]}
    for row in rows:
        g = _audit.group(row)
        assert by_motor[row["motor"]]["usable"] == g["passes"], row["motor"]
        assert sorted(by_motor[row["motor"]]["why_not"]) == sorted(list(g["fails"]) +
                                                                   list(g["unmeasured"])), row["motor"]


def test_the_readme_gear_block_is_the_commands_own_output():
    # the gear block now carries the audit's verdict on the group, so it is generated, not pasted
    import subprocess
    import sys as _sys
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = subprocess.run([_sys.executable, "-m", "drivelab", "gear", "--target", "30", "40", "50"],
                         cwd=root, capture_output=True, text=True, check=True).stdout.rstrip("\n")
    readme = open(os.path.join(root, "README.md")).read()
    assert out in readme, "the gear block in the README is not what the command prints"


def test_the_readme_esc_model_table_is_the_commands_own_output():
    import subprocess
    import sys as _sys
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = subprocess.run([_sys.executable, "-m", "drivelab", "esc-loss", "--esc-rdson",
                          "0.002", "0.004", "0.008"],
                         cwd=root, capture_output=True, text=True, check=True).stdout.rstrip("\n")
    readme = open(os.path.join(root, "README.md")).read()
    assert out in readme, "the esc-model table in the README is not what the command prints"


def test_a_series_resistance_costs_less_than_the_efficiency_it_stands_for():
    # the claim the section makes: at this car's currents a constant efficiency is far harsher than
    # the conduction loss the drive actually has
    import json as _json
    from drivelab import vehicle
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    rows = _json.load(open(os.path.join(root, "results", "fit_results.json")))["rows"]
    motor = {"Ke": rows[0]["Ke"], "R_ohm": rows[0]["R_mohm"] / 1000.0, "vmax": 11.1 / 3 ** 0.5}
    car = dict(battery_v=11.1, gear_ratio=6.0, wheel_radius_m=0.035, mass_kg=1.2,
               current_limit_a=30.0, target_speed_mps=10.0, t_end=30.0)
    rep = vehicle.esc_models(motor, **car)
    eff95 = [r for r in rep["rows"] if r["kind"] == "efficiency" and abs(r["value"] - 0.95) < 1e-9][0]
    res8 = [r for r in rep["rows"] if r["kind"] == "resistance" and abs(r["value"] - 0.008) < 1e-9][0]
    assert eff95["top_delta_pct"] < res8["top_delta_pct"] - 1.0, (eff95, res8)
    assert eff95["t10_delta_pct"] > res8["t10_delta_pct"] + 10.0, (eff95, res8)


def test_the_switching_term_is_exactly_the_bus_scale_it_claims_to_be():
    """The section's claim: an edge loss proportional to V and I is a bus scale, so it is one here."""
    from drivelab import vehicle
    motor = {"Ke": 0.006, "R_ohm": 0.08}
    car = dict(sensitivity.DEMO)
    eff = vehicle.switching_efficiency(20000.0, 60e-9)
    assert abs(eff - (1.0 - 3 * 20000.0 * 60e-9)) < 1e-15
    assert vehicle.switching_efficiency(0.0, 60e-9) == 1.0, "no switching frequency is an ideal switch"
    switch = vehicle.simulate(motor, esc_switch_hz=20000.0, esc_switch_s=60e-9, **car)
    scaled = vehicle.simulate(motor, esc_efficiency=eff, **car)
    assert abs(switch["simulated_top_speed_kmh"] - scaled["simulated_top_speed_kmh"]) < 1e-9
    assert abs(switch["simulated_0_to_target_s"] - scaled["simulated_0_to_target_s"]) < 1e-9
    lossless = vehicle.simulate(motor, **car)
    assert switch["simulated_top_speed_kmh"] < lossless["simulated_top_speed_kmh"]
    assert vehicle.switching_efficiency(40000.0, 60e-9) < eff, "twice the frequency is twice the loss"


def test_the_switching_and_conduction_terms_cross_over_with_current():
    # the section says which term wins where: switching at the top speed, conduction at the launch
    import json as _json
    from drivelab import vehicle
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    rows = _json.load(open(os.path.join(root, "results", "fit_results.json")))["rows"]
    motor = {"Ke": rows[0]["Ke"], "R_ohm": rows[0]["R_mohm"] / 1000.0}
    car = dict(battery_v=11.1, gear_ratio=6.0, wheel_radius_m=0.035, mass_kg=1.2,
               current_limit_a=30.0, target_speed_mps=10.0, t_end=30.0)
    ref = vehicle.simulate(motor, **car)
    i_top = ref["current_at_top_speed_a"]
    hz, t_sw, v = 20000.0, 60e-9, car["battery_v"]

    def watts(i):
        return vehicle.ESC_LEGS * hz * t_sw * v * i, 0.008 * i * i

    sw_top, cond_top = watts(i_top)
    assert sw_top > cond_top, (i_top, sw_top, cond_top)
    sw_launch, cond_launch = watts(car["current_limit_a"])
    assert cond_launch > sw_launch, (car["current_limit_a"], sw_launch, cond_launch)


def test_a_constant_drop_is_the_loss_that_bites_at_light_current():
    # the section's claim: a fixed voltage in series is proportional to current alone, so at the top
    # of the range - where the current has fallen - it is the term that decides the speed
    import json as _json
    from drivelab import vehicle
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    rows = _json.load(open(os.path.join(root, "results", "fit_results.json")))["rows"]
    motor = {"Ke": rows[0]["Ke"], "R_ohm": rows[0]["R_mohm"] / 1000.0}
    car = dict(battery_v=11.1, gear_ratio=6.0, wheel_radius_m=0.035, mass_kg=1.2,
               current_limit_a=30.0, target_speed_mps=10.0, t_end=30.0)
    ref = vehicle.simulate(motor, **car)
    drop = vehicle.simulate(motor, esc_drop_v=0.7, **car)
    res = vehicle.simulate(motor, esc_resistance_ohm=0.008, **car)
    i_top = ref["current_at_top_speed_a"]
    assert 0.7 * i_top > 10.0 * 0.008 * i_top ** 2, (i_top, 0.7 * i_top, 0.008 * i_top ** 2)
    lost_drop = ref["simulated_top_speed_kmh"] - drop["simulated_top_speed_kmh"]
    lost_res = ref["simulated_top_speed_kmh"] - res["simulated_top_speed_kmh"]
    assert lost_drop > 10.0 * lost_res, (lost_drop, lost_res)
    assert drop["simulated_0_to_target_s"] is None, "0.7 V costs this car its target speed"
    assert vehicle.simulate(motor, esc_drop_v=0.0, **car)["simulated_top_speed_kmh"] ==         ref["simulated_top_speed_kmh"]


def test_the_switching_loss_is_flat_in_duty_because_the_model_is_linear():
    # the section's claim: no duty dependence is possible here, and the reason is the linearity
    from drivelab import vehicle
    rep = vehicle.switching_duty_table(i_mean_a=30.0)
    losses = [r["switching_w"] for r in rep["rows"]]
    assert max(losses) - min(losses) < 1e-12, losses
    for d in (0.05, 0.5, 0.95):
        e = vehicle.switching_edges(30.0, 6.0, d)
        assert abs(0.5 * (e["i_low_a"] + e["i_high_a"]) - 30.0) < 1e-12
    assert vehicle.switching_edges(2.0, 6.0, 0.5)["i_low_a"] < 0.0


def test_the_readme_switch_duty_table_is_the_commands_own_output():
    import subprocess
    import sys as _sys
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = subprocess.run([_sys.executable, "-m", "drivelab", "esc-loss", "--switch-edges",
                          "--current", "30"],
                         cwd=root, capture_output=True, text=True, check=True).stdout.rstrip("\n")
    readme = open(os.path.join(root, "README.md")).read()
    assert out in readme, "the duty table in the README is not what the command prints"


def test_the_dead_interval_is_a_fortieth_of_the_device_drop():
    # the section's claim: dead-time conduction is real, small, and separable from the constant drop
    from drivelab import vehicle
    assert abs(vehicle.dead_time_drop_v(0.7, 1e-6, 20000.0) - 0.028) < 1e-9
    assert vehicle.dead_time_drop_v(0.7, 2e-6, 20000.0) == 2 * vehicle.dead_time_drop_v(0.7, 1e-6, 20000.0)
    assert vehicle.dead_time_drop_v(2.0, 1e-6, 40000.0) > 0.15, "an IGBT at 40 kHz is not negligible"
    assert vehicle.dead_time_drop_v(0.7, 0.0, 20000.0) == 0.0


def test_the_readme_dead_time_table_is_the_commands_own_output():
    import subprocess
    import sys as _sys
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = subprocess.run([_sys.executable, "-m", "drivelab", "esc-loss", "--esc-drop", "0.7",
                          "--esc-dead-time", "1e-6", "--switch-hz", "20000"],
                         cwd=root, capture_output=True, text=True, check=True).stdout.rstrip("\n")
    readme = open(os.path.join(root, "README.md")).read()
    assert out in readme, "the dead-time table in the README is not what the command prints"


def test_the_readme_drop_table_is_the_commands_own_output():
    import subprocess
    import sys as _sys
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = subprocess.run([_sys.executable, "-m", "drivelab", "esc-loss", "--esc-rdson", "0.008",
                          "--switch-hz", "20000", "--switch-s", "60e-9",
                          "--esc-drop", "0.7", "1.4"],
                         cwd=root, capture_output=True, text=True, check=True).stdout.rstrip("\n")
    readme = open(os.path.join(root, "README.md")).read()
    assert out in readme, "the drop table in the README is not what the command prints"


def test_the_readme_switch_table_is_the_commands_own_output():
    import subprocess
    import sys as _sys
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = subprocess.run([_sys.executable, "-m", "drivelab", "esc-loss", "--esc-rdson", "0.008",
                          "--switch-hz", "10000", "20000", "40000", "--switch-s", "60e-9"],
                         cwd=root, capture_output=True, text=True, check=True).stdout.rstrip("\n")
    readme = open(os.path.join(root, "README.md")).read()
    assert out in readme, "the switch table in the README is not what the command prints"


def test_the_limits_do_not_call_dead_time_missing():
    """The Limits went stale once already: the dead interval got a model and Limits kept saying no."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    text = open(os.path.join(root, "README.md")).read()
    flat = " ".join(text.split())
    start = text.index("## Limits")
    nxt = text.find("\n## ", start + 3)
    limits = " ".join((text[start:] if nxt < 0 else text[start:nxt]).split())
    assert "--esc-dead-time" in limits, "Limits should name the dead-time model that exists"
    for stale in ("dead time and the diode drop are not modelled",
                  "Dead time and the diode's forward drop are still missing",
                  "nothing here models dead-time conduction separately"):
        assert stale not in flat, stale


def test_every_flag_the_limits_name_exists_in_the_cli():
    """A Limits section that prices an option the parser does not have is a claim about nothing."""
    import re
    from drivelab import __main__ as cli
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    text = open(os.path.join(root, "README.md")).read()
    start = text.index("## Limits")
    nxt = text.find("\n## ", start + 3)
    limits = text[start:] if nxt < 0 else text[start:nxt]
    named = sorted(set(re.findall(r"--[a-z0-9][a-z0-9-]+", limits)))
    parser = cli.build_parser()
    known = set()
    for action in parser._actions:
        for sub in getattr(action, "choices", {}) or {}:
            pass
    for action in parser._actions:
        known.update(action.option_strings)
    for name, sub in parser._subparsers._group_actions[0].choices.items():
        for action in sub._actions:
            known.update(action.option_strings)
    missing = [f for f in named if f not in known]
    assert named, "no flags found in the Limits section"
    assert not missing, "Limits names flags the CLI does not have: %s" % missing


def test_the_thermal_chain_settles_at_the_total_resistance_whatever_the_split():
    """Where the capacity sits cannot move the steady temperature: only the total resistance can."""
    rep = thermal.chain_sweep(0.060, 30.0)
    rows = rep["rows"]
    assert len(rows) == 3
    settles = [r["t_wind_c"] for r in rows]
    assert max(settles) - min(settles) < 0.05, settles
    for r in rows:
        assert abs(r["rise_k"] - r["predicted_rise_k"]) < 0.05 * r["predicted_rise_k"], r
        assert abs(r["predicted_rise_k"] - r["p_loss_w"] * r["total_rth_k_per_w"]) < 1e-9, r


def test_where_the_capacity_sits_is_worth_a_factor_in_when():
    """Same totals, same loss, and the time to the limit spans more than a factor of two."""
    rep = thermal.chain_sweep(0.060, 30.0)
    by = {r["split"]: r for r in rep["rows"]}
    assert by["mount"]["t_limit_s"] < by["even"]["t_limit_s"] < by["winding"]["t_limit_s"]
    assert by["winding"]["t_limit_s"] / by["mount"]["t_limit_s"] > 2.0
    # the one lump at the same capacity is the winding-heavy chain to a few percent, and the
    # repository's default capacity answers six times faster than any of them
    lump = next(r for r in rep["lumps"] if r["total_cth_j_per_k"] == 48.0)
    assert abs(lump["t_limit_s"] - by["winding"]["t_limit_s"]) / by["winding"]["t_limit_s"] < 0.05
    default = next(r for r in rep["lumps"] if r["total_cth_j_per_k"] < 10.0)
    assert by["mount"]["t_limit_s"] / default["t_limit_s"] > 2.0


def test_the_chain_matches_the_one_lump_when_the_capacity_is_all_at_the_winding():
    """A three-node chain with no capacity anywhere else has to reproduce the closed form."""
    R, p = 0.060, 30.0
    config = {"rth_winding_to_case_k_per_w": 2.0, "rth_case_to_mount_k_per_w": 1.0e-3,
              "rth_mount_to_amb_k_per_w": 1.0e-3, "cth_winding_j_per_k": 48.0,
              "cth_case_j_per_k": 0.5, "cth_mount_j_per_k": 0.5}
    rep = thermal.chain_run(p * p * R, config, t_end_s=600.0, dt_s=0.01)
    tau = 2.0 * 49.0
    steady = p * p * R * 2.0
    closed = -tau * math.log(1.0 - (thermal.DEFAULT_T_MAX_C - thermal.DEFAULT_T_AMB_C) / steady)
    assert abs(rep["t_limit_s"] - closed) / closed < 0.05, (rep["t_limit_s"], closed)


def test_the_readme_quotes_the_chain_table_it_measured():
    text = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             "README.md")).read()
    assert thermal.chain_markdown(thermal.chain_sweep(0.060, 30.0)) in text
    flat = " ".join(text.split())
    rep = thermal.chain_sweep(0.060, 30.0)
    by = {r["split"]: r for r in rep["rows"]}
    assert "%.1f s" % by["mount"]["t_limit_s"] in flat
    assert "%.1f s" % by["winding"]["t_limit_s"] in flat


def test_fit_refuses_a_dataset_the_report_was_not_built_from():
    """A report records its dataset's hash, and fit will not overwrite one built from other rows.

    The provenance line carries a generation date, and the upstream project re-cuts its file
    without changing the rows, so the date cannot tell a re-cut from a different dataset. The hash
    can, and a refusal is the only version of that check nobody scrolls past.
    """
    import tempfile
    from drivelab import __main__ as cli
    with tempfile.TemporaryDirectory() as d:
        assert cli.committed_hash(d) is None
        assert cli.check_data("a" * 64, d, False) is None
        with open(os.path.join(d, "fit_report.md"), "w") as fh:
            fh.write("Dataset: x, sha256 %s.\n" % ("a" * 64))
        assert cli.check_data("a" * 64, d, False) == "a" * 64
        try:
            cli.check_data("b" * 64, d, False)
        except SystemExit as exc:
            msg = str(exc)
            assert "refusing" in msg, msg
            assert "b" * 12 in msg and "a" * 12 in msg, msg
        else:
            raise AssertionError("a different dataset was fitted without being asked")
        assert cli.check_data("b" * 64, d, True) == "a" * 64
        with open(os.path.join(d, "fit_report.md"), "w") as fh:
            fh.write("Dataset: FPV-DB open dataset, generated 2026-12-09, 200 motors.\n")
        assert cli.committed_hash(d) == ""
        try:
            cli.check_data("b" * 64, d, False)
        except SystemExit as exc:
            assert "no dataset hash" in str(exc), str(exc)
        else:
            raise AssertionError("a report with no hash was overwritten silently")


def test_the_committed_report_records_the_hash_of_the_data_it_was_fitted_to():
    import re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    text = open(os.path.join(root, "results", "fit_report.md")).read()
    found = re.search(r"sha256 ([0-9a-f]{64})", text)
    assert found, "the committed report does not record its dataset's hash"



def test_the_motor_constant_falls_with_magnet_temperature():
    from drivelab import vehicle
    assert abs(vehicle.ke_at(0.006, 25.0) - 0.006) < 1e-15
    assert abs(vehicle.ke_at(0.006, 125.0) - 0.006 * (1.0 - 0.0011 * 100.0)) < 1e-15
    # the coefficient is a fall, not a rise: a hot magnet spins faster for the same volts
    assert vehicle.ke_at(0.006, 120.0) < vehicle.ke_at(0.006, 25.0)


def test_a_hot_magnet_makes_the_car_faster_and_the_numbers_are_the_ones_in_the_readme():
    import json as _json
    import re
    from drivelab import vehicle
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    rows = _json.load(open(os.path.join(root, "results", "fit_results.json")))["rows"]
    best = rows[0]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    rep = vehicle.magnet_sweep(motor, battery_v=11.1, gear_ratio=6.0, wheel_radius_m=0.035,
                               mass_kg=1.2, current_limit_a=30.0, target_speed_mps=10.0, t_end=30.0)
    tops = [r["top_kmh"] for r in rep["rows"]]
    assert tops[0] < tops[1] < tops[2], tops
    # the README's table is the one this sweep produces, every row
    text = " ".join(open(os.path.join(root, "README.md")).read().split())
    for line in vehicle.magnet_markdown(rep).splitlines():
        assert " ".join(line.split()) in text, line


def test_the_coupled_magnet_converges_and_is_worth_more_than_either_half():
    import json
    _root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    doc = json.load(open(os.path.join(_root, "results", "fit_results.json")))
    best = doc["rows"][0]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    rep = vehicle.magnet_coupled_table(
        motor, battery_v=11.1, gear_ratio=6.0, wheel_radius_m=0.035, current_limit_a=30.0,
        target_speed_mps=10.0)["steady"]
    assert rep["converged"] is True
    last = rep["rows"][-1]
    assert last["top_kmh"] > rep["cold_magnet_top_kmh"]
    assert last["t10_s"] < rep["cold_magnet_t10_s"]
    # the control: with the magnet at the winding's temperature, Ke has to be the value at that
    # temperature, or the loop is not closed at all
    assert abs(last["ke"] - vehicle.ke_at(motor["Ke"], last["t_magnet_c"])) < 1e-9
    text = " ".join(open(os.path.join(_root, "README.md")).read().split())
    for line in vehicle.magnet_coupled_markdown(rep).splitlines():
        assert " ".join(line.split()) in text, line


def test_without_protection_the_coupled_magnet_runs_away():
    # the model has no demagnetisation limit; the coupling makes that visible rather than hiding it
    import json
    _root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    doc = json.load(open(os.path.join(_root, "results", "fit_results.json")))
    best = doc["rows"][0]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    rep = vehicle.magnet_coupled_table(
        motor, battery_v=11.1, gear_ratio=6.0, wheel_radius_m=0.035, current_limit_a=30.0,
        target_speed_mps=10.0)["runaway"]
    rows = rep["rows"]
    assert rows[-1]["winding_peak_c"] > 200.0, rows
    assert rows[-1]["t_magnet_c"] > 200.0, rows
    assert rows[-1]["top_kmh"] == 0.0, rows
    text = " ".join(open(os.path.join(_root, "README.md")).read().split())
    for line in vehicle.magnet_coupled_markdown(rep).splitlines():
        assert " ".join(line.split()) in text, line


# ---- the load family that is not a propeller ------------------------------------------------
def test_every_load_family_recovers_the_parameters_it_was_built_from():
    fam = {r["family"]: r for r in loadfamily.family_fit_case(r_current_frac_per_a=0.0)}
    assert set(fam) == {"propeller", "constant", "viscous", "inertial"}, fam
    for name, r in fam.items():
        # a plant that is exactly the model the fit inverts comes back to within a couple of percent
        assert abs(r["r_err_pct"]) < 4.0, (name, r)
        assert abs(r["ke_err_pct"]) < 1.0, (name, r)


def test_a_nonlinear_winding_makes_each_family_land_on_its_own_current_band():
    fam = {r["family"]: r for r in loadfamily.family_fit_case(r_current_frac_per_a=0.01)}
    # the propeller samples the lowest currents and comes back closest; the inertia the highest and worst
    assert fam["propeller"]["r_err_pct"] < fam["inertial"]["r_err_pct"], fam
    assert fam["inertial"]["current_hi_a"] > fam["propeller"]["current_hi_a"] + 10.0, fam


def test_the_validation_does_not_transfer_even_where_the_fit_does():
    rep = loadfamily.transfer_case(r_current_frac_per_a=0.01)
    rows = {r["family"]: r for r in rep["rows"]}
    # every wheel family has rows outside the propeller range, and the error there is the larger one
    for name, r in rows.items():
        assert r["outside"] > 0, (name, r)
        if r["err_speed_pct_inside"] is not None and r["err_speed_pct_outside"] is not None:
            assert r["err_speed_pct_outside"] >= r["err_speed_pct_inside"], (name, r)
    # and the family that reaches furthest pays the most
    assert rows["inertial"]["err_speed_pct_outside"] > 3.0 * rows["inertial"]["err_speed_pct_inside"]


def test_the_readme_quotes_both_load_family_tables():
    readme = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               "README.md")).read()
    for line in loadfamily.family_fit_markdown(loadfamily.family_fit_case()).splitlines():
        assert line in readme, line
    for line in loadfamily.transfer_markdown(
            loadfamily.transfer_case(r_current_frac_per_a=0.01)).splitlines():
        assert line in readme, line


def test_the_switching_loss_is_flat_across_the_duty_range():
    lo = vehicle.drive_loss_at_duty(30.0, 0.1, 11.1)
    hi = vehicle.drive_loss_at_duty(30.0, 0.9, 11.1)
    assert abs(lo["p_switch_w"] - hi["p_switch_w"]) < 1e-12, (lo, hi)


def test_a_synchronous_bridge_loses_the_same_watts_at_every_duty():
    rep = vehicle.drive_duty_table()
    losses = [r["p_loss_w"] for r in rep["synchronous"]]
    assert max(losses) - min(losses) < 1e-9, losses


def test_the_drive_efficiency_falls_as_the_duty_falls():
    rep = vehicle.drive_duty_table()
    eff = [r["efficiency"] for r in rep["synchronous"]]
    assert eff == sorted(eff), eff
    # the throughput falls tenfold while the loss does not move, so the drop is large
    assert eff[0] < 0.9 and eff[-1] > 0.97, eff


def test_a_body_diode_trades_conduction_for_duty():
    rep = vehicle.drive_duty_table()
    diode = [r["p_diode_w"] for r in rep["diode"]]
    assert diode == sorted(diode, reverse=True), diode
    assert diode[0] > 7.0 * diode[-1], diode
    # and the non-synchronous drive is worse everywhere, by more at the bottom
    sync = [r["efficiency"] for r in rep["synchronous"]]
    dio = [r["efficiency"] for r in rep["diode"]]
    assert all(d < s for d, s in zip(dio, sync))
    assert (sync[0] - dio[0]) > 4.0 * (sync[-1] - dio[-1])


def test_a_duty_outside_the_range_is_rejected():
    for bad in (0.0, -0.2, 1.5):
        try:
            vehicle.drive_loss_at_duty(30.0, bad, 11.1)
        except ValueError:
            continue
        raise AssertionError("duty %r should be rejected" % bad)


def test_the_readme_quotes_the_duty_table():
    readme = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               "README.md")).read()
    rows = [line for line in vehicle.drive_duty_markdown(vehicle.drive_duty_table()).splitlines()
            if line.startswith("|")]
    assert len(rows) == 14, rows
    for line in rows:
        assert line in readme, line


def test_the_current_limit_does_not_bind_on_this_car():
    from drivelab import current
    rep = current.current_error_case()
    tops = {round(r["top_kmh"], 9) for r in rep["rows"]}
    times = {r["t10_s"] for r in rep["rows"]}
    assert len(tops) == 1 and len(times) == 1, (tops, times)
    # and the mechanism, so the flat answer is not a silent no-op
    for r in rep["rows"]:
        assert r["traction_limited"] is True, r
        assert r["current_at_top_a"] < 0.5 * r["limit_a"], r


def test_the_current_case_would_bind_if_the_limit_were_low_enough():
    from drivelab import current
    rep = current.current_error_case(errors_a=(-27.0, 0.0))
    lo, hi = rep["rows"]
    assert lo["top_kmh"] < hi["top_kmh"] or lo["t10_s"] > hi["t10_s"], (lo, hi)


def test_the_readme_quotes_the_current_table():
    from drivelab import current
    readme = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               "README.md")).read()
    for line in current.current_error_markdown(current.current_error_case()).splitlines():
        if line.startswith("|"):
            assert line in readme, line


# the shape inside the tolerance: the same bound drawn three ways
_SPREAD_SHAPES_CACHE = {}


def _spread_shapes():
    if "rows" in _SPREAD_SHAPES_CACHE:
        return _SPREAD_SHAPES_CACHE["rows"]
    import json
    from drivelab import vehicle
    rows = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                      "results", "fit_results.json")))["rows"]
    best = rows[0]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    car = {"battery_v": 11.1, "gear_ratio": 6.0, "wheel_radius_m": 0.035, "mass_kg": 1.2,
           "current_limit_a": 30.0, "target_speed_mps": 10.0, "t_end": 30.0}
    _SPREAD_SHAPES_CACHE["rows"] = vehicle.spread_shape_table(motor, n=200, seed=0, **car)
    return _SPREAD_SHAPES_CACHE["rows"]


def test_the_shape_inside_the_tolerance_moves_the_envelope_by_more_than_a_factor_of_two():
    rows = {r["shape"]: r for r in _spread_shapes()}
    widths = [r["top_width"] for r in rows.values()]
    assert max(widths) / min(widths) > 2.0, widths
    assert rows["normal"]["top_width"] < rows["uniform"]["top_width"] < rows["corner"]["top_width"], widths


def test_the_shape_inside_the_tolerance_does_not_move_the_verdict():
    assert all(r["miss_target"] == 0 for r in _spread_shapes())


def test_the_committed_spread_shape_report_is_the_one_the_code_produces():
    import json
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    committed = json.load(open(os.path.join(root, "results", "spread_shape.json")))["rows"]
    fresh = _spread_shapes()
    assert len(committed) == len(fresh), (len(committed), len(fresh))
    for a, b in zip(committed, fresh):
        for key in ("shape", "top_p5", "top_p95", "t10_p5", "t10_p95", "miss_target"):
            assert abs(a[key] - b[key]) < 1e-9 if isinstance(a[key], float) else a[key] == b[key], (key, a, b)


def test_the_readme_quotes_the_spread_shape_table():
    from drivelab import vehicle
    readme = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               "README.md")).read()
    for line in vehicle.spread_shape_markdown(_spread_shapes()).splitlines():
        if line.startswith("|"):
            assert line in readme, line


# --- reverse recovery: the edge loss that does not fall with the current --------------------
_coss = vehicle.coss_table()
_coss_cur = vehicle.coss_current_table()
_coss_vol = vehicle.coss_voltage_table()


def test_the_capacitance_loss_is_C_V_squared_f_per_leg():
    row = _coss["rows"][2]
    assert abs(row["coss_w"] - 3.0 * row["coss_f"] * 11.1 ** 2 * 20000.0) < 1e-12, row
    # and it does not move with the current, which is the whole point of it
    assert abs(_coss_cur["rows"][0]["coss_w"] - _coss_cur["rows"][-1]["coss_w"]) < 1e-12


def test_the_crossover_is_c_v_over_the_edge_time():
    assert abs(_coss["rows"][2]["crossover_a"] - 2e-9 * 11.1 / 60e-9) < 1e-12, _coss["rows"][2]
    # below it the capacitance is the larger half of the edge, above it the overlap is
    assert _coss_cur["rows"][0]["share_pct"] > 40.0 and _coss_cur["rows"][-1]["share_pct"] < 2.0


def test_the_capacitance_goes_as_the_square_of_the_bus_and_the_overlap_does_not():
    first, last = _coss_vol["rows"][0], _coss_vol["rows"][-1]
    ratio_v = last["v_bus"] / first["v_bus"]
    assert abs(last["coss_w"] / first["coss_w"] - ratio_v ** 2) < 1e-9
    assert abs(last["switching_w"] / first["switching_w"] - ratio_v) < 1e-9
    assert last["share_pct"] > 2.5 * first["share_pct"]


def test_the_readme_quotes_the_capacitance_table():
    for line in vehicle.coss_markdown(_coss, _coss_cur, _coss_vol).splitlines():
        if line.startswith("|"):
            assert line in open(os.path.join(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__))), "README.md")).read(), line

_rep = vehicle.qrr_table()
_cur = vehicle.qrr_current_table()


def test_a_recovery_charge_is_an_edge_time_of_qrr_over_i():
    assert abs(vehicle.equivalent_edge_time_s(60e-9, 50e-9, 30.0)
               - (60e-9 + 50e-9 / 30.0)) < 1e-18
    assert abs(vehicle.equivalent_edge_time_s(60e-9, 0.0, 30.0) - 60e-9) < 1e-18


def test_the_recovery_loss_is_the_bus_and_the_frequency_and_the_charge():
    row = _rep["rows"][2]
    assert abs(row["recovery_w"] - 3.0 * 20000.0 * 50e-9 * 11.1) < 1e-12


def test_the_overlap_loss_does_not_move_with_the_charge():
    assert len({r["switching_w"] for r in _rep["rows"]}) == 1


def test_the_recovery_share_falls_as_the_current_rises():
    shares = [r["share_pct"] for r in _cur["rows"]]
    assert shares == sorted(shares, reverse=True)
    assert abs(_cur["crossover_a"] - 50e-9 / 60e-9) < 1e-12


def test_the_readme_quotes_the_recovery_tables():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "README.md")) as fh:
        text = fh.read()
    for line in vehicle.qrr_markdown(_rep, _cur).splitlines():
        if line.startswith("|"):
            assert line in text, line


def test_the_diode_curve_is_priced_where_it_is_not_a_constant():
    """A diode is v0 + rd I. The intercept is the published row; the slope is the one it cannot see."""
    rows = vehicle.diode_curve_sweep()
    by = {(r["device"], r["i_mean_a"]): r for r in rows}
    # the curve is the constant plus rd I^2 (1 - D), which is the closed form it has to match
    for r in rows:
        closed = (r["p_diode_flat_w"] + r["rd_ohm"] * r["i_mean_a"] ** 2 * (1.0 - r["duty"]))
        assert abs(closed - r["p_diode_curve_w"]) < 1e-9, (r["device"], r["i_mean_a"])
    # zero slope is the constant model, exactly
    flat = vehicle.drive_loss_at_duty(30.0, 0.1, 11.1, diode_v=0.7)
    curved = vehicle.drive_loss_at_duty(30.0, 0.1, 11.1, diode_v=0.7, diode_rd_ohm=0.0)
    assert flat["p_diode_w"] == curved["p_diode_w"] == 0.7 * 30.0 * 0.9
    # and the slope bites with the current, not without it: the error grows with the load
    assert by[("silicon body diode", 30.0)]["error_pct"] > 10.0
    assert by[("silicon body diode", 2.5)]["error_pct"] < 3.0
    # on the dead interval the same slope is a fraction of a milliohm, which is why the row stands
    assert all(r["dead_time_slope_ohm"] < 0.001 for r in rows)
    text = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             "README.md")).read()
    for line in vehicle.diode_curve_markdown(rows).splitlines():
        if line.startswith("|"):
            assert line in text, line


def test_the_coercivity_line_ends_where_it_should_and_never_goes_negative():
    """A magnet has no coercivity below zero: past the zero crossing the material is gone."""
    from drivelab import thermal as th
    assert abs(th.coercivity_ka_per_m(20.0) - 955.0) < 1e-9
    assert th.coercivity_ka_per_m(201.8) < 0.1
    assert th.coercivity_ka_per_m(201.9) == 0.0
    assert th.coercivity_ka_per_m(300.0) == 0.0
    assert abs(th.zero_coercivity_c() - 201.8181818181818) < 1e-9
    vals = [th.coercivity_ka_per_m(t) for t in (20.0, 100.0, 150.0, 190.0)]
    assert all(b < a for a, b in zip(vals, vals[1:])), vals


def test_the_demagnetising_current_falls_with_temperature_and_with_a_tighter_coupling():
    from drivelab import thermal as th
    assert th.demag_current_a(20.0, 2.0) > th.demag_current_a(150.0, 2.0)
    assert abs(th.demag_current_a(20.0, 1.0) - 2.0 * th.demag_current_a(20.0, 2.0)) < 1e-9
    # and the row the section rests on: 30 A is safe until the magnet is well past any car's range
    assert th.demag_current_a(150.0, 5.0) > 30.0
    assert th.demag_current_a(180.0, 5.0) < 30.0


def test_the_readme_quotes_the_demagnetisation_table():
    import os
    from drivelab import thermal as th
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    text = open(os.path.join(root, "README.md")).read()
    for line in th.demag_markdown(th.demag_rows()).splitlines():
        if line.startswith("|"):
            assert line in text, line

# --- the pack's own resistance, over the whole run rather than only at the hold -----------
def _pack_rows():
    import json as _json
    import os as _os
    rows = _json.load(open(_os.path.join(_os.path.dirname(_os.path.dirname(
        _os.path.abspath(__file__))), "results", "fit_results.json")))["rows"]
    motor = {"Ke": rows[0]["Ke"], "R_ohm": rows[0]["R_mohm"] / 1000.0}
    base = dict(battery_v=11.1, gear_ratio=6.0, wheel_radius_m=0.035, mass_kg=1.2,
                current_limit_a=30.0, target_speed_mps=10.0, t_end=30.0)
    return vehicle.pack_sag_rows(motor, base, packs=(0.0, 0.02, 0.04, 0.10, 0.20))


def test_the_pack_sweep_reproduces_the_demo_car_with_no_pack():
    """The row the README has always quoted, from the code this time."""
    r = _pack_rows()[0]
    assert abs(r["top_kmh"] - 37.83) < 0.05, r
    assert abs(r["t_target_s"] - 1.342) < 0.01, r


def test_a_bigger_pack_costs_top_speed_and_the_launch_monotonically():
    rows = _pack_rows()
    tops = [r["top_kmh"] for r in rows]
    assert tops == sorted(tops, reverse=True), tops
    times = [r["t_target_s"] for r in rows if r["t_target_s"] is not None]
    assert times == sorted(times), times
    # the launch pays a larger share than the top speed at every step, which is the section's claim
    for a, b in zip(rows, rows[1:]):
        if b["t_delta_pct"] is not None:
            assert b["t_delta_pct"] > abs(b["top_delta_pct"]), (a, b)


def test_a_pack_big_enough_stops_the_car_reaching_the_target():
    r = _pack_rows()[-1]
    assert r["t_target_s"] is None and r["t_delta_pct"] is None, r


def test_the_readme_quotes_the_pack_sweep():
    import os as _os
    text = open(_os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
                              "README.md")).read()
    for line in vehicle.pack_sag_markdown(_pack_rows()).splitlines():
        assert line in text, line


def test_a_car_on_the_flat_does_not_roll_back():
    """The control: with no drive and no slope there is nothing to move it."""
    rows = vehicle.rollback_rows(grades=(0.0,))
    assert not rows[0]["moves"] and rows[0]["distance_m"] == 0.0, rows[0]


def test_and_a_grade_inside_the_rolling_resistance_does_not_either():
    """The second control, and it is arithmetic: the balance is tan(theta) = crr, 2% here."""
    rows = {r["grade_pct"]: r for r in vehicle.rollback_rows()}
    assert not rows[2.0]["moves"], rows[2.0]
    assert rows[5.0]["moves"], rows[5.0]
    assert abs(rows[2.0]["a_rest_mps2"]) < 0.01, rows[2.0]


def test_a_steeper_hill_rolls_back_sooner():
    rows = [r for r in vehicle.rollback_rows() if r["moves"]]
    times = [r["times_s"][1.0] for r in rows]
    assert all(a > b for a, b in zip(times, times[1:])), times


def test_the_readme_quotes_the_rollback_table():
    text = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             "README.md")).read()
    for line in vehicle.rollback_markdown(vehicle.rollback_rows()).splitlines():
        if line.startswith("|"):
            assert line in text, line



_dcm = vehicle.dcm_table()


def test_the_ripple_is_V_D_one_minus_D_over_L_f_and_is_zero_at_both_ends_of_the_range():
    assert abs(vehicle.ripple_current_a(11.1, 0.5, 10e-6, 20000.0)
               - 11.1 * 0.25 / (10e-6 * 20000.0)) < 1e-12
    assert vehicle.ripple_current_a(11.1, 0.0) == 0.0 and vehicle.ripple_current_a(11.1, 1.0) == 0.0
    assert vehicle.ripple_current_a(11.1, 0.5) > vehicle.ripple_current_a(11.1, 0.4)


def test_the_boundary_is_half_the_ripple_and_goes_as_the_inductance_and_the_frequency():
    assert abs(vehicle.critical_current_a(11.1, 0.5)
               - 0.5 * vehicle.ripple_current_a(11.1, 0.5)) < 1e-12
    assert abs(vehicle.critical_current_a(11.1, 0.5, 20e-6)
               / vehicle.critical_current_a(11.1, 0.5, 10e-6) - 0.5) < 1e-12
    assert abs(vehicle.critical_current_a(11.1, 0.5, 10e-6, 40000.0)
               / vehicle.critical_current_a(11.1, 0.5) - 0.5) < 1e-12


def test_the_cars_top_speed_current_is_inside_discontinuous_conduction_at_a_half_duty():
    rows = {r["duty"]: r for r in _dcm["rows"]}
    assert rows[0.5]["verdict"] == "discontinuous"
    assert abs(rows[0.5]["critical_a"] - 6.94) < 0.01
    # and the two ends of the duty range are where it is not, by a tenth of a per cent
    assert rows[0.1]["verdict"] == "continuous" and rows[0.9]["verdict"] == "continuous"
    assert 2.49 < rows[0.1]["critical_a"] < 2.5


def test_halving_the_inductance_doubles_the_boundary_in_every_row():
    for r in _dcm["rows"]:
        assert abs(r["critical_half_h"] / r["critical_a"] - 2.0) < 1e-12, r


def test_the_readme_quotes_the_dcm_table():
    for line in vehicle.dcm_markdown(_dcm).splitlines():
        if line.startswith("|"):
            assert line in open(os.path.join(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__))), "README.md")).read(), line


def test_the_rms_factor_of_a_triangle_from_zero_is_two_over_root_three_d():
    # the shape in discontinuous conduction: mean I_pk d / 2, mean square I_pk^2 d / 3
    for d in (0.1, 0.25, 0.5, 0.9):
        assert abs(vehicle.dcm_rms_factor(d) - 2.0 / math.sqrt(3.0 * d)) < 1e-12, d
    # and a full duty is the smallest it can be, which is the same number the CCM case tends to
    assert abs(vehicle.dcm_rms_factor(1.0) - 2.0 / math.sqrt(3.0)) < 1e-12
    assert abs(vehicle.dcm_rms_factor(0.1) - 3.651483717) < 1e-6


def test_no_ripple_is_the_mean_current_and_nothing_else():
    # the control: every copper loss in this file is the ripple-free case, so the factor has to be 1
    for i in (2.5, 10.0, 30.0):
        assert abs(vehicle.ccm_rms_factor(i, 0.0) - 1.0) < 1e-12, i
    rows = vehicle.copper_ripple_rows()
    for r in rows:
        assert abs(r["loss_true_w"] - (r["rms_factor"] * r["i_mean_a"]) ** 2 * 0.05) < 1e-12, r
        assert abs(r["rise_true_k"] - r["loss_true_w"] * 2.0) < 1e-12, r


def test_the_ripple_only_matters_where_the_drive_is_discontinuous():
    rows = vehicle.copper_ripple_rows()
    # at the launch current the two columns agree to a couple of per cent
    launch = [r for r in rows if r["i_mean_a"] == 30.0]
    assert launch and all(r["loss_ratio"] < 1.02 for r in launch), launch
    # at the current the car cruises at, at a quarter duty, the mean-current loss is five times low
    cruise = [r for r in rows if r["i_mean_a"] == 2.5 and r["duty"] == 0.25][0]
    assert cruise["mode"] == "discontinuous" and cruise["loss_ratio"] > 5.0, cruise


def test_the_continuous_rating_falls_by_the_factor_and_the_readme_quotes_it():
    i_cont = thermal.continuous_current(0.05)
    for duty, quoted in ((0.1, 8.44), (0.25, 13.35), (0.5, 18.87), (0.9, 25.32)):
        rating = i_cont / vehicle.dcm_rms_factor(duty)
        assert abs(rating - quoted) < 0.01, (duty, rating, quoted)
        assert ("%.2f A" % rating) in open(os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "README.md")).read(), duty


def test_the_readme_quotes_the_ripple_table():
    for line in vehicle.copper_ripple_markdown(vehicle.copper_ripple_rows()).splitlines():
        if line.startswith("|"):
            assert line in open(os.path.join(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__))), "README.md")).read(), line


def test_the_brake_needs_nothing_on_the_flat_and_the_rolling_force_is_not_its_job():
    rows = vehicle.brake_rows(grades=(0.0, 30.0))
    flat = [r for r in rows if r["grade_pct"] == 0.0]
    assert all(r["brake_force_n"] == 0.0 for r in flat), flat
    assert all(r["force_n"] > 0.0 for r in flat), "the drive still resists rolling resistance"
    steep = [r for r in rows if r["grade_pct"] == 30.0][0]
    assert abs(steep["brake_force_n"] - (steep["grade_force_n"] - steep["roll_force_n"])) < 1e-12


def test_the_clamp_force_is_the_torque_over_mu_r_and_falls_with_the_pad():
    rows = vehicle.brake_rows(grades=(30.0,))
    for r in rows:
        assert abs(r["clamp_force_n"] - r["wheel_torque_nm"] / (r["pad_mu"] * r["disc_radius_m"])) < 1e-9
    by_mu = {r["pad_mu"]: r["clamp_force_n"] for r in rows}
    lo, hi = min(by_mu), max(by_mu)
    assert abs(by_mu[lo] / by_mu[hi] - hi / lo) < 1e-9, (by_mu, lo, hi)


def test_the_brake_is_a_force_where_the_drive_is_a_thermal_budget():
    """The section's point: the brake's answer has no thermal path in it and the drive's has."""
    motor = {"Ke": 0.0100, "R_ohm": 0.050, "vmax": 11.1 / 3 ** 0.5}
    cool = vehicle.hold(motor, battery_v=11.1, gear_ratio=6.0, wheel_radius_m=0.035,
                        mass_kg=6.0, grade_pct=30.0, current_limit_a=30.0,
                        thermal={"rth_k_per_w": 2.0, "cth_j_per_k": 8.0})
    hot = vehicle.hold(motor, battery_v=11.1, gear_ratio=6.0, wheel_radius_m=0.035,
                       mass_kg=6.0, grade_pct=30.0, current_limit_a=30.0,
                       thermal={"rth_k_per_w": 8.0, "cth_j_per_k": 32.0})
    assert cool["steady_winding_c"] < hot["steady_winding_c"], (cool, hot)
    rows = vehicle.brake_rows(grades=(30.0,))
    assert all("steady_winding_c" not in r for r in rows)
    assert all(r["clamp_force_n"] > 0.0 for r in rows)


def test_the_readme_quotes_the_brake_table():
    for line in vehicle.brake_markdown(vehicle.brake_rows()).splitlines():
        if line.startswith("|"):
            assert line in open(os.path.join(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__))), "README.md")).read(), line


def _release_car(**kw):
    """The README's 6 kg, 30% grade, 30 A car, for the brake's release time."""
    import json as _json
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    best = _json.load(open(os.path.join(root, "results", "fit_results.json")))["rows"][0]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    return vehicle.brake_release_rows(motor, battery_v=7.4, gear_ratio=8.0, wheel_radius_m=0.035,
                                      mass_kg=6.0, current_limit_a=30.0, grade_pct=30.0, **kw)


def test_the_release_time_costs_nothing_when_the_clamp_is_already_gone():
    """The control: a brake that has let go does no work, so the pad's energy has to read zero."""
    rows = _release_car()
    control = [r for r in rows if r["tau_s"] == 0.0]
    for r in control:
        assert r["pad_j"] == 0.0, r
    launch = [r for r in control if r["factor"] == max(x["factor"] for x in rows)][0]
    assert abs(launch["move_s"] - vehicle.BRAKE_RELEASE_DEAD_S) < 0.02, launch
    assert launch["distance_1s_m"] > 0.5, launch


def test_a_slow_release_delays_the_launch_and_charges_the_pad():
    rows = _release_car()
    fast = max(r["factor"] for r in rows)
    launchers = [r for r in rows if r["factor"] == fast]
    moves = [r["move_s"] for r in launchers]
    assert moves == sorted(moves), moves
    pad = [r["pad_j"] for r in launchers]
    assert pad == sorted(pad), pad
    assert pad[-1] > 0.1, pad
    assert launchers[-1]["distance_1s_m"] < launchers[0]["distance_1s_m"] - 0.3, launchers


def test_the_same_lag_buys_roll_back_when_the_drive_cannot_hold():
    rows = _release_car()
    slow = min(r["factor"] for r in rows)
    rollers = [r for r in rows if r["factor"] == slow]
    assert all(r["distance_1s_m"] < 0.0 for r in rollers), rollers
    # the clamp that has not let go yet is holding the car, so a slower release rolls back less
    assert rollers[-1]["distance_1s_m"] > rollers[0]["distance_1s_m"] + 0.2, rollers


def test_a_drive_that_holds_the_grade_needs_no_brake_at_any_release_time():
    rows = _release_car()
    held = [r for r in rows if r["factor"] == 1.0]
    assert len(held) == len(vehicle.BRAKE_RELEASE_TAUS), held
    for r in held:
        assert r["move_s"] is None, r
        assert r["pad_j"] == 0.0, r


def test_the_readme_quotes_the_release_table():
    rows = _release_car()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    text = open(os.path.join(root, "README.md")).read()
    for line in vehicle.brake_release_markdown(rows).splitlines():
        assert line in text, line


def test_the_axle_table_is_zero_on_the_flat_and_moves_forward_on_a_grade():
    rows = vehicle.axle_brake_rows(grades=(0.0, 40.0), biases=(0.6,))
    flat, steep = rows
    assert flat["use_front"] == 0.0 and flat["use_rear"] == 0.0, flat      # rolling resistance holds it
    assert steep["front_n"] > flat["front_n"] and steep["rear_n"] < flat["rear_n"], (flat, steep)


def test_the_ideal_bias_is_the_static_split_on_the_flat_and_moves_forward_with_grade():
    flat = vehicle.axle_brake_rows(grades=(0.0,), biases=(0.5,))[0]
    assert abs(flat["ideal_bias"] - vehicle.FRONT_AXLE_SHARE) < 1e-12, flat
    grades = (0.0, 10.0, 30.0, 40.0)
    ideals = [vehicle.axle_brake_rows(grades=(g,), biases=(0.5,))[0]["ideal_bias"] for g in grades]
    assert all(b > a for a, b in zip(ideals, ideals[1:])), ideals
    assert abs(ideals[0] - 0.5) < 1e-12 and abs(ideals[-1] - 0.62) < 1e-9, ideals


def test_a_centre_of_gravity_on_the_ground_puts_no_load_transfer_in_at_all():
    ideals = [vehicle.axle_brake_rows(grades=(g,), biases=(0.5,), cog_height_m=0.0)[0]["ideal_bias"]
              for g in (0.0, 20.0, 40.0)]
    assert len(set(round(x, 12) for x in ideals)) == 1, ideals
    assert abs(ideals[0] - 0.5) < 1e-12, ideals


def test_the_grade_a_bias_can_hold_falls_with_the_tyre_and_with_a_rearward_bias():
    limits = [vehicle.grade_limit_pct(0.6, tyre_mu=mu) for mu in (1.0, 0.6, 0.4, 0.3, 0.2)]
    assert all(b < a for a, b in zip(limits, limits[1:])), limits
    assert 70.0 < limits[0] < 75.0, limits
    assert 30.0 < limits[3] < 33.0, limits
    #: more of the force on the front raises the limit, because the front is the axle the grade loads
    biases = [vehicle.grade_limit_pct(b) for b in vehicle.BRAKE_BIASES]
    assert all(b > a for a, b in zip(biases, biases[1:])), biases


def test_fade_is_the_cold_clamp_over_the_faded_coefficient_and_the_floor_is_what_stops_it():
    rows = vehicle.fade_rows(temperatures=(20.0, 400.0, 600.0), pad_mus=(0.45,))
    cold, hot, hottest = rows
    assert abs(cold["clamp_force_n"] - 81.0) < 0.6, cold
    assert abs(hot["clamp_force_n"] / cold["clamp_force_n"] - 2.0) < 1e-9, (cold, hot)
    assert abs(hottest["clamp_force_n"] / cold["clamp_force_n"] - 1.0 / vehicle.FADE_FLOOR) < 1e-9
    # the floor is doing the work at the top: without it the coefficient would be below it
    assert vehicle.fade_mu(0.45, 600.0) == 0.45 * vehicle.FADE_FLOOR


def test_the_readme_quotes_both_new_tables():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    text = open(os.path.join(root, "README.md")).read()
    for line in vehicle.axle_brake_markdown(vehicle.axle_brake_rows()).splitlines():
        assert line in text, line
    for line in vehicle.fade_markdown(vehicle.fade_rows()).splitlines():
        assert line in text, line


def test_the_descent_temperature_is_the_energy_over_the_capacity():
    """The closed form: m g H (sin - crr cos), a share of it into the disc, over its own capacity."""
    row = vehicle.descent_temperature_rows(drops_m=(100.0,), grade_pct=40.0)[0]
    slope = math.atan(0.40)
    want = 6.0 * vehicle.G * 100.0 * (math.sin(slope) - 0.02 * math.cos(slope))
    assert abs(row["energy_j"] - want) < 1e-9, (row["energy_j"], want)
    assert abs(row["disc_rise_k"] - 0.5 * want / (0.35 * 500.0)) < 1e-9, row


def test_a_kilometre_of_descent_does_not_reach_the_fade_curve():
    """The answer the section turns on: this car cannot heat a pad into fade, and the table says so."""
    big = max(vehicle.descent_temperature_rows(), key=lambda r: r["drop_m"])
    assert big["drop_m"] == 1000.0
    assert big["disc_temp_c"] < 150.0, big
    assert big["disc_temp_c"] < vehicle.FADE_REFERENCE_C + 100.0, big


def test_the_descent_rise_is_linear_in_the_drop():
    rows = {r["drop_m"]: r for r in vehicle.descent_temperature_rows(drops_m=(50.0, 100.0))}
    assert abs(rows[100.0]["disc_rise_k"] - 2.0 * rows[50.0]["disc_rise_k"]) < 1e-12, rows


def test_the_readme_quotes_the_descent_table():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    text = open(os.path.join(root, "README.md")).read()
    for line in vehicle.descent_temperature_markdown(vehicle.descent_temperature_rows()).splitlines():
        assert line in text, line


def test_the_runner_is_the_last_thing_in_this_file():
    """A runner that sits mid-file silently exempts every test defined after it.

    This file had exactly that: 25 test functions were defined below the `__main__` block, so the
    block collected 155 of 180 and printed "all 155 tests passed". One of the 25 then failed the
    moment it ran. The guard is the fix, so it has to check the file it lives in.
    """
    import os
    import re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    source = open(os.path.join(root, "tests", "test_drivelab.py")).read()
    #: rindex, not index: the guard's own body contains the string it searches for, so the first
    #: match is inside this function and every test defined below it is invisible to the count -
    #: which is how two tests added on 26 December sat below the boundary the guard was checking
    i = source.rindex('if __name__ == "__main__":')
    after = source[i:]
    #: nothing but the runner's own body and whitespace may follow it
    tail = re.sub(r'if __name__ == "__main__":(.|\n)*', '', after)
    assert tail.strip() == "", tail[:200]
    #: and every test function has to be defined above it
    above = source[:i]
    assert len(re.findall(r"^def test_", above, flags=re.MULTILINE)) == \
        len(re.findall(r"^def test_", source, flags=re.MULTILINE))



def test_the_hold_time_is_linear_in_the_capacity_and_logarithmic_in_the_resistance():
    """The sweep's shape, from the closed form: t = -rth cth ln(1 - (Tmax - Ta)/(P rth))."""
    import json
    from drivelab import vehicle as V
    b = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                    "results", "fit_results.json")))["rows"][0]
    motor = {"Ke": b["Ke"], "R_ohm": b["R_mohm"] / 1000.0, "vmax": 11.1 / 3 ** 0.5}
    rows = V.hold_thermal_rows(motor, battery_v=11.1, gear_ratio=5.0, wheel_radius_m=0.035,
                               mass_kg=6.0)
    at_two = [r for r in rows if r["rth_k_per_w"] == 2.0]
    assert all(r["hold_time_s"] is not None for r in at_two), at_two
    for a, c in zip(at_two, at_two[1:]):
        assert abs(c["hold_time_s"] / a["hold_time_s"]
                   - c["cth_j_per_k"] / a["cth_j_per_k"]) < 0.02, (a, c)
    thin = [r for r in rows if r["rth_k_per_w"] == min(r["rth_k_per_w"] for r in rows)]
    assert all(r["hold_time_s"] is None for r in thin), thin
    assert all(r["steady_winding_c"] < 140.0 for r in thin), thin


def test_the_hold_thermal_table_is_quoted_in_the_readme():
    import json
    from drivelab import vehicle as V
    b = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                    "results", "fit_results.json")))["rows"][0]
    motor = {"Ke": b["Ke"], "R_ohm": b["R_mohm"] / 1000.0, "vmax": 11.1 / 3 ** 0.5}
    md = V.hold_thermal_markdown(V.hold_thermal_rows(motor, battery_v=11.1, gear_ratio=5.0,
                                                     wheel_radius_m=0.035, mass_kg=6.0))
    text = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             "README.md")).read()
    for line in md.splitlines():
        if line.startswith("|"):
            assert line in text, line


if __name__ == "__main__":
    tests = [(name, fn) for name, fn in sorted(globals().items())
             if name.startswith("test_") and callable(fn)]
    for name, fn in tests:
        fn()
        print("ok  ", name)
    print("all %d tests passed" % len(tests))
