"""Runnable without pytest: python tests/test_drivelab.py"""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from drivelab import fit, thermal, vehicle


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


if __name__ == "__main__":
    test_fit_recovers_constants()
    test_split_is_by_prop()
    test_physically_valid_rejects_nonsense()
    test_label_mismatch_is_not_an_exclusion()
    test_vehicle_is_physically_sane()
    test_thermal_limits_scale_the_right_way()
    print("all tests passed")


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
    m = {"Ke": 0.0058, "R_ohm": 0.05}
    times = []
    for grade in (25.0, 30.0, 40.0):
        res = vehicle.simulate(m, battery_v=7.4, gear_ratio=8.0, wheel_radius_m=0.035,
                               mass_kg=6.0, current_limit_a=30.0, t_end=60.0,
                               grade_pct=grade,
                               thermal={"rth_k_per_w": 2.0, "cth_j_per_k": 8.0,
                                        "t_amb_c": 25.0, "t_max_c": 120.0})
        times.append(res["overheat_at_s"])
        assert res["winding_temp_c_max"] > 120.0, (grade, res["winding_temp_c_max"])
        assert abs(res["continuous_current_a"]
                   - thermal.continuous_current(0.05, 2.0, 25.0, 120.0, hot=True)) < 1e-9
    assert times[0] > times[1] > times[2], times


def test_a_worse_thermal_path_overheats_sooner():
    m = {"Ke": 0.0058, "R_ohm": 0.05}
    kw = dict(battery_v=7.4, gear_ratio=8.0, wheel_radius_m=0.035, mass_kg=6.0,
              current_limit_a=30.0, t_end=60.0, grade_pct=30.0)
    good = vehicle.simulate(m, **kw, thermal={"rth_k_per_w": 1.0})
    bad = vehicle.simulate(m, **kw, thermal={"rth_k_per_w": 4.0})
    assert bad["overheat_at_s"] < good["overheat_at_s"], (good["overheat_at_s"], bad["overheat_at_s"])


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
    bad["voltage_v"] = bad["voltage_v"] + 0.5          # 500 mV of extra drop the model cannot see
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
