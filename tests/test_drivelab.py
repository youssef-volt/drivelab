"""Runnable without pytest: python tests/test_drivelab.py"""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from drivelab import fit, vehicle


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


if __name__ == "__main__":
    test_fit_recovers_constants()
    test_split_is_by_prop()
    test_physically_valid_rejects_nonsense()
    test_label_mismatch_is_not_an_exclusion()
    test_vehicle_is_physically_sane()
    print("all tests passed")
