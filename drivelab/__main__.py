"""Command line: fit the model to the dataset, or run the simulated vehicle."""
import argparse, hashlib, json, os, re
import textwrap
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from . import pick
from .pick import SHORT_BAR
from . import audit, data, fit, gearing, jsonout, report, sensitivity, thermal, vehicle


#: the report records the dataset's content hash, because its generation date does not tell a
#: re-cut of the same rows from a different dataset
HASH_RE = re.compile(r"sha256 ([0-9a-f]{64})")


def data_sha256(path):
    """The dataset file's content hash."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def committed_hash(out_dir):
    """The hash the report already on disk carries, or None if there is no report or no hash."""
    path = os.path.join(out_dir, "fit_report.md")
    if not os.path.exists(path):
        return None
    with open(path) as fh:
        head = fh.read(2000)
    found = HASH_RE.search(head)
    return found.group(1) if found else ""


def check_data(digest, out_dir, accept_new_data):
    """Refuse to fit a dataset the report on disk was not built from.

    A warning would be scrolled past. The report's provenance line carries a date, and the upstream
    project re-cuts its file without changing the rows, so the date alone cannot tell a re-cut from
    a change in the data - the hash can. Returns the hash the report carried ("" for a report that
    predates the hash, None for no report at all), which the caller writes into the new report.
    """
    previous = committed_hash(out_dir)
    if previous is None or previous == digest:
        return previous
    if accept_new_data:
        return previous
    if previous == "":
        raise SystemExit(
            "refusing to write a report: the one at %s carries no dataset hash, so whether this "
            "dataset is the one it was built from cannot be checked. Re-run with --accept-new-data "
            "to fit anyway; the new report records the hash %s." % (out_dir, digest[:12]))
    raise SystemExit(
        "refusing to write a report: the dataset's content hash is %s and the report at %s was "
        "built from %s. The rows have changed, so every number below would be a different "
        "measurement. Re-run with --accept-new-data to fit the new data; the report will say it "
        "changed." % (digest[:12], out_dir, previous[:12]))


def cmd_fit(args):
    rows, audit = report.fit_dataset(args.data, one_voltage=args.one_voltage)
    summ = report.summary(rows, audit)
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "fit_results.json"), "w") as fh:
        jsonout.dump({"summary": summ, "audit": audit, "rows": rows}, fh, indent=1)
    doc = data.load_motors(args.data)
    digest = data_sha256(args.data)
    previous = check_data(digest, args.out, args.accept_new_data)
    note = (f"Dataset: FPV-DB open dataset, generated {doc.get('generated')}, "
            f"{doc.get('count')} motors, licence {doc.get('license')}, sha256 {digest}.")
    if previous and previous != digest:
        note += (f" The data changed since the previous report, which carried sha256 {previous}; "
                 f"this one was fitted to the new data and accepted with --accept-new-data.")
    elif previous == "":
        note += (" The previous report carried no dataset hash; this one does, so the next run "
                 "can tell a re-cut of the same rows from a different dataset.")
    with open(os.path.join(args.out, "fit_report.md"), "w") as fh:
        fh.write(report.markdown(rows, summ, note, audit))

    # plot: predicted vs measured for the best group, and the error distribution
    best = rows[0]
    motor = next(m for m in doc["items"] if m.get("slug") == best["slug"])
    brows = data.bench_rows(motor)
    train, test = fit.split_by_prop(brows, best["held_out_prop"])
    model = fit.fit_model(train, with_offset=best["with_offset"])
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    xs = [r["rpm"] for r in test]
    ys = [fit.predict(model, r)[0] * 60 / (2 * 3.141592653589793) for r in test]
    ax[0].scatter(xs, ys, s=18)
    lim = max(xs + ys) * 1.05
    ax[0].plot([0, lim], [0, lim], "k--", lw=1)
    ax[0].set_xlabel("measured rpm (held-out prop)")
    ax[0].set_ylabel("predicted rpm")
    ax[0].set_title(f"{best['motor']}  median err {best['err_speed_pct']:.1f}%")
    errs = [r["err_speed_pct"] for r in rows]
    ax[1].hist(errs, bins=15)
    ax[1].set_xlabel("median held-out speed error (%)")
    ax[1].set_ylabel("motors")
    ax[1].set_title(f"{len(rows)} motors, median {summ['median_err_speed_pct']:.1f}%")
    fig.tight_layout()
    fig.savefig(os.path.join(args.out, "fit_plot.png"), dpi=130)
    print(jsonout.dumps(summ, indent=1))
    print("audit:", jsonout.dumps({k: v for k, v in audit.items() if k != "excluded"}))
    for e in audit["excluded"][:5]:
        print("excluded:", e)
    print("best:", best["motor"], "kv", best["kv_label"], "err", round(best["err_speed_pct"], 1))
    return rows


def cmd_magnet(args):
    """The same car with the magnet hot: Ke falls, and the speed it reaches goes up."""
    with open(args.fit) as fh:
        rows = json.load(fh)["rows"]
    best = rows[args.rank]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    rep = vehicle.magnet_sweep(
        motor, temps_c=tuple(args.temps), battery_v=args.battery, gear_ratio=args.gear,
        wheel_radius_m=args.wheel, mass_kg=args.mass, current_limit_a=args.current,
        target_speed_mps=args.target, t_end=30.0)
    if args.json:
        print(jsonout.dumps(rep, indent=1))
        return
    print(vehicle.magnet_markdown(rep))


def cmd_rotor_node(args):
    """Where the magnet sits when the rotor has a path of its own."""
    with open(args.fit) as fh:
        rows = json.load(fh)["rows"]
    best = rows[args.rank]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    rep = vehicle.rotor_node_rows(
        motor, battery_v=args.battery, gear_ratio=args.gear, wheel_radius_m=args.wheel,
        current_limit_a=args.current, target_speed_mps=args.target, mass_kg=6.0, grade_pct=0.0,
        t_end=180.0, foldback=True)
    if args.json:
        print(jsonout.dumps(rep, indent=1))
        return
    print("the run's winding peak was %.1f C" % rep["winding_peak_c"])
    print(vehicle.rotor_node_markdown(rep))
    return


def cmd_magnet_coupled(args):
    """The magnet at the winding's own temperature, and the run where nothing stops it."""
    with open(args.fit) as fh:
        rows = json.load(fh)["rows"]
    best = rows[args.rank]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    rep = vehicle.magnet_coupled_table(
        motor, battery_v=args.battery, gear_ratio=args.gear, wheel_radius_m=args.wheel,
        current_limit_a=args.current, target_speed_mps=args.target)
    if args.json:
        print(jsonout.dumps(rep, indent=1))
        return
    print("held by the protection (6 kg, flat, foldback on)")
    print(vehicle.magnet_coupled_markdown(rep["steady"]))
    print("")
    print("nothing holds it (6 kg, 30% grade, foldback off)")
    print(vehicle.magnet_coupled_markdown(rep["runaway"]))
    return


def cmd_hold_sag(args):
    """How much pack resistance it takes before the drive cannot hold the hill at all."""
    with open(args.fit) as fh:
        rows = json.load(fh)["rows"]
    best = rows[args.rank]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0, "vmax": args.battery / 3 ** 0.5}
    rep = vehicle.hold_sag(motor, battery_v=args.battery, gear_ratio=args.gear,
                           wheel_radius_m=args.wheel, mass_kg=args.mass,
                           grade_pct=args.grade, current_limit_a=args.current)
    if args.json:
        print(jsonout.dumps(rep, indent=1))
        return rep
    print(vehicle.hold_sag_markdown(rep))
    return rep


def cmd_spread(args):
    """What unit-to-unit variation in the motor does to the car."""
    with open(args.fit) as fh:
        rows = json.load(fh)["rows"]
    best = rows[args.rank]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    car = {"battery_v": args.battery, "gear_ratio": args.gear, "wheel_radius_m": args.wheel,
           "mass_kg": args.mass, "current_limit_a": args.current,
           "target_speed_mps": args.target, "t_end": 30.0}
    rep = vehicle.spread(motor, n=args.units, seed=args.seed, r_pct=args.r_tol,
                         ke_pct=args.ke_tol, **car)
    if args.json:
        print(jsonout.dumps(rep, indent=1))
        return rep
    print(vehicle.spread_markdown(rep))
    return rep


def cmd_spread_shape(args):
    """The same unit-to-unit tolerance drawn three ways: what the shape inside the bound is worth."""
    with open(args.fit) as fh:
        rows = json.load(fh)["rows"]
    best = rows[args.rank]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    car = {"battery_v": args.battery, "gear_ratio": args.gear, "wheel_radius_m": args.wheel,
           "mass_kg": args.mass, "current_limit_a": args.current,
           "target_speed_mps": args.target, "t_end": 30.0}
    rep = vehicle.spread_shape_table(motor, n=args.units, seed=args.seed, r_pct=args.r_tol,
                                     ke_pct=args.ke_tol, **car)
    if args.json:
        print(jsonout.dumps({"rows": rep}, indent=1))
        return rep
    print(vehicle.spread_shape_markdown(rep))
    return rep


def cmd_esc_loss(args):
    """What the drive's own losses cost, and where in the run they cost it."""
    with open(args.fit) as fh:
        rows = json.load(fh)["rows"]
    best = rows[args.rank]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0, "vmax": args.battery / 3 ** 0.5}
    car = {"battery_v": args.battery, "gear_ratio": args.gear, "wheel_radius_m": args.wheel,
           "mass_kg": args.mass, "current_limit_a": args.current,
           "target_speed_mps": args.target, "t_end": 30.0}
    if args.switch_edges:
        rep = vehicle.switching_duty_table(i_mean_a=args.current, f_switch_hz=args.switch_hz_edges,
                                           t_switch_s=args.switch_s, v_bus=args.battery)
        if args.json:
            print(jsonout.dumps(rep, indent=1))
            return rep
        print(vehicle.switching_duty_markdown(rep))
        return rep
    if args.esc_rdson or args.switch_hz or args.esc_drop or args.esc_dead_time:
        rep = vehicle.esc_models(motor, efficiencies=tuple(args.efficiencies),
                                 resistances=tuple(args.esc_rdson or ()),
                                 switching=[(hz, args.switch_s) for hz in (args.switch_hz or ())],
                                 drops=tuple(args.esc_drop or ()),
                                 dead_time=({"t_dead_s": args.esc_dead_time,
                                             "diode_v": args.esc_diode_v,
                                             "f_switch_hz": (args.switch_hz or [20000.0])[0]}
                                            if args.esc_dead_time else None),
                                 **car)
        if args.json:
            print(jsonout.dumps(rep, indent=1))
            return rep
        print(vehicle.esc_models_markdown(rep))
        return rep
    rep = vehicle.esc_loss(motor, efficiencies=tuple(args.efficiencies), **car)
    if args.json:
        print(jsonout.dumps(rep, indent=1))
        return rep
    print(vehicle.esc_loss_markdown(rep))
    return rep


def cmd_qrr(args):
    """Reverse recovery: the half of the edge loss that does not fall with the current."""
    rep = vehicle.qrr_table(qrrs=tuple(args.qrr), i_mean_a=args.current,
                            f_switch_hz=args.switch_hz_edges, t_switch_s=args.switch_s,
                            v_bus=args.battery)
    cur = vehicle.qrr_current_table(qrr_c=args.qrr[2] if len(args.qrr) > 2 else 50e-9,
                                    currents=tuple(args.currents),
                                    f_switch_hz=args.switch_hz_edges, t_switch_s=args.switch_s,
                                    v_bus=args.battery)
    if args.json:
        print(jsonout.dumps({"table": rep, "currents": cur}, indent=1))
        return rep
    print(vehicle.qrr_markdown(rep, cur))
    return rep


def cmd_coss(args):
    """Output capacitance: the edge loss that is the square of the pack and does not fall with load."""
    rep = vehicle.coss_table(coss_f=tuple(args.coss), i_mean_a=args.current,
                             f_switch_hz=args.switch_hz_edges, t_switch_s=args.switch_s,
                             v_bus=args.battery)
    cur = vehicle.coss_current_table(coss_f=args.coss[2] if len(args.coss) > 2 else 2e-9,
                                     currents=tuple(args.currents),
                                     f_switch_hz=args.switch_hz_edges, t_switch_s=args.switch_s,
                                     v_bus=args.battery)
    vol = vehicle.coss_voltage_table(coss_f=args.coss[2] if len(args.coss) > 2 else 2e-9,
                                     buses=tuple(args.buses), f_switch_hz=args.switch_hz_edges,
                                     i_mean_a=2.5, t_switch_s=args.switch_s)
    if args.json:
        print(jsonout.dumps({"table": rep, "currents": cur, "buses": vol}, indent=1))
        return rep
    print(vehicle.coss_markdown(rep, cur, vol))
    return rep


def cmd_rollback(args):
    """What the car does once the drive lets go of the hill: nothing, or a roll-back."""
    rows = vehicle.rollback_rows(grades=tuple(args.grade), mass_kg=args.mass, crr=args.crr,
                                 speeds=tuple(args.speed))
    if args.json:
        print(jsonout.dumps(rows, indent=1))
        return rows
    print(vehicle.rollback_markdown(rows))
    return rows


def cmd_dcm(args):
    """Discontinuous conduction: where the winding current reaches zero before the period ends."""
    rep = vehicle.dcm_table(duties=tuple(args.duty), v_bus=args.battery,
                            inductance_h=args.inductance, f_switch_hz=args.switch_hz,
                            half_h=args.half_inductance, car_current_a=args.current)
    if args.json:
        print(jsonout.dumps(rep, indent=1))
        return rep
    print(vehicle.dcm_markdown(rep))
    return rep


def cmd_ripple(args):
    """What the ripple does to the copper loss, at the currents the car actually runs."""
    rows = vehicle.copper_ripple_rows(r_ohm=args.resistance, rth_k_per_w=args.rth,
                                      v_bus=args.battery, inductance_h=args.inductance,
                                      f_switch_hz=args.switch_hz,
                                      currents=tuple(args.current), duties=tuple(args.duty))
    if args.json:
        print(jsonout.dumps(rows, indent=1))
        return rows
    print(vehicle.copper_ripple_markdown(rows))
    return rows


def cmd_esc_duty(args):
    """The drive's losses across the duty range, where the loss and the power part company."""
    rep = vehicle.drive_duty_table(i_mean_a=args.current, duties=tuple(args.duty),
                                   v_bus=args.battery, f_switch_hz=args.switch_hz_edges,
                                   t_switch_s=args.switch_s, rds_on_ohm=args.esc_rdson,
                                   diode_v=args.esc_diode_v)
    if args.json:
        print(jsonout.dumps(rep, indent=1))
        return rep
    print(vehicle.drive_duty_markdown(rep))
    return rep


def cmd_v0(args):
    """What the fitted voltage offset would do if the simulation used it."""
    with open(args.fit) as fh:
        rows = json.load(fh)["rows"]
    rep = vehicle.v0_effect(rows, limit=args.show)
    if args.json:
        print(jsonout.dumps({k: v for k, v in rep.items() if k != "all_rows"}, indent=1))
        return rep
    print(textwrap.fill(
        "The fit returns three numbers per motor - R, Ke and a fixed voltage offset V0 - and the "
        "vehicle simulation has only ever used the first two. This is what using the third would "
        "cost: the demo car, once with V0 at zero and once with each motor's own fitted value.",
        width=92))
    print()
    print(vehicle.v0_markdown(rep))
    print(textwrap.fill(
        "Of the %d motors, %d move the top speed by more than 1%% and the median move is %.2f%%. The "
        "sign of the extreme rows is the interesting part: a negative V0 says the pack delivers more "
        "than its terminal voltage, which no wiring does. It is the fit absorbing something else - "
        "the throttle-to-duty mapping, most likely - so it is not a drop to subtract, and the "
        "simulation keeps V0 at zero on purpose. What the table says is which motors that choice "
        "matters for, and it is not all of them."
        % (rep["motors"], rep["over_1pct"], rep["median_abs_pct"]), width=92))
    return rep


def cmd_launch(args):
    """Where a launch spends its time: on the traction cap or on the motor."""
    with open(args.fit) as fh:
        rows = json.load(fh)["rows"]
    if not 0 <= args.rank < len(rows):
        raise SystemExit("rank %d out of range: %d groups in %s" % (args.rank, len(rows), args.fit))
    best = rows[args.rank]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    out = vehicle.launch(motor, battery_v=args.battery, gear_ratio=args.gear,
                         wheel_radius_m=args.wheel, mass_kg=args.mass,
                         current_limit_a=args.current, target_speed_mps=args.target,
                         mus=tuple(args.mus))
    if args.json:
        print(jsonout.dumps(out, indent=2))
        return out
    print(textwrap.fill(
        "%s, %.2f kg car, %.1f:1 gear, %.0f mm wheel, %.1f V battery, %.0f A limit."
        % (best["motor"], args.mass, args.gear, 1000 * args.wheel, args.battery, args.current),
        width=92))
    print("The launch is a traction problem until the cap lets go, then a motor problem:")
    print()
    print(vehicle.launch_markdown(out, target_speed_mps=args.target))
    print(textwrap.fill(
        "The coefficient is a guess - nobody measured a tyre here - and the table says what the "
        "guess is worth: the cap holds for most of the run to %.0f m/s, and moving mu by 20%% "
        "either way moves that time by a sixth to a third. The cap lets go at a speed rather than "
        "a time, and that speed barely moves with mu, because it is where the motor's torque "
        "finally drops under the tyre's - which is why this assumption is a lever on the launch "
        "and not on the top speed." % args.target, width=92))
    return out


def cmd_thermal_chain(args):
    """Where the thermal capacity sits, at a fixed total resistance and capacity."""
    rep = thermal.chain_sweep(args.r_mohm / 1000.0, args.current)
    if args.json:
        print(jsonout.dumps(rep, indent=1))
        return rep
    print(thermal.chain_markdown(rep))
    print("")
    rows = rep["rows"]
    fast = min(rows, key=lambda r: r["t_limit_s"] or 1e9)
    slow = max(rows, key=lambda r: r["t_limit_s"] or -1.0)
    print("At the same total resistance and the same total capacity, where that capacity sits is "
          "worth %.1f times in when the winding reaches the limit - %.1f s with it at the mount "
          "against %.1f s with it in the winding - and nothing at all in where it settles: every row "
          "reads %.1f C, which is the loss times the total resistance and nothing else."
          % ((slow["t_limit_s"] or 0.0) / (fast["t_limit_s"] or 1.0), fast["t_limit_s"],
             slow["t_limit_s"], rows[0]["t_wind_c"]))
    lump = next(r for r in rep["lumps"] if abs(r["total_cth_j_per_k"] - 48.0) < 1e-9)
    print("The one-lump model at that capacity is within %.1f%% of the winding-heavy chain, so the "
          "chain buys nothing while the mass is near the winding - it is worth it when the mass is "
          "away from it." % (100.0 * abs(lump["t_limit_s"] - rows[0]["t_limit_s"]) / rows[0]["t_limit_s"]))
    return rep


def cmd_hold(args):
    """What it takes to hold the car still on a grade, and for how long."""
    with open(args.fit) as fh:
        rows = json.load(fh)["rows"]
    if not 0 <= args.rank < len(rows):
        raise SystemExit("rank %d out of range: %d groups in %s" % (args.rank, len(rows), args.fit))
    best = rows[args.rank]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0,
             "vmax": args.battery / 3 ** 0.5}
    out = [vehicle.hold(motor, battery_v=args.battery, gear_ratio=args.gear,
                        wheel_radius_m=args.wheel, mass_kg=args.mass, grade_pct=g,
                        current_limit_a=args.current,
                        thermal={"rth_k_per_w": args.rth, "cth_j_per_k": args.cth})
           for g in args.grades]
    if args.json:
        print(jsonout.dumps(out, indent=1))
        return out
    print(vehicle.hold_markdown(out))
    return out


def cmd_brake(args):
    """What a brake would have to hold, which the hold section says is not in the model."""
    rows = vehicle.brake_rows(grades=args.grades, pad_mus=tuple(args.mu),
                              disc_radius_m=args.disc, mass_kg=args.mass,
                              wheel_radius_m=args.wheel)
    if args.json:
        print(jsonout.dumps(rows, indent=1))
        return rows
    print(vehicle.brake_markdown(rows))
    return rows


def cmd_brake_release(args):
    """What the release time of a brake costs, which the brake table says is not in the model."""
    with open(args.fit) as fh:
        rows = json.load(fh)["rows"]
    if not 0 <= args.rank < len(rows):
        raise SystemExit("rank %d out of range: %d groups in %s" % (args.rank, len(rows), args.fit))
    best = rows[args.rank]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    out = vehicle.brake_release_rows(motor, battery_v=args.battery, gear_ratio=args.gear,
                                     wheel_radius_m=args.wheel, mass_kg=args.mass,
                                     grade_pct=args.grade, current_limit_a=args.current,
                                     pad_mu=args.mu, taus=tuple(args.tau), dead_s=args.dead,
                                     factors=tuple(args.factor))
    if args.json:
        print(jsonout.dumps(out, indent=1))
        return out
    print(vehicle.brake_release_markdown(out))
    return out


def cmd_brake_axle(args):
    """Which axle runs out of grip first, and the bias that keeps both of them off it."""
    rows = vehicle.axle_brake_rows(grades=args.grades, biases=tuple(args.bias),
                                   mass_kg=args.mass, wheelbase_m=args.wheelbase,
                                   cog_height_m=args.cog, front_share=args.front,
                                   tyre_mu=args.tyre_mu)
    if args.json:
        print(jsonout.dumps(rows, indent=1))
        return rows
    print(vehicle.axle_brake_markdown(rows))
    return rows


def cmd_brake_descent(args):
    """How hot a descent makes the disc, which the fade table needs and never had."""
    rows = vehicle.descent_temperature_rows(drops_m=tuple(args.drop), grade_pct=args.grade,
                                            mass_kg=args.mass, capacity_j_per_k=args.capacity,
                                            share=args.share)
    if args.json:
        print(jsonout.dumps(rows, indent=1))
        return rows
    print(vehicle.descent_temperature_markdown(rows))
    return rows


def cmd_brake_fade(args):
    """What a pad that fades costs in clamp force, which the brake table does not have."""
    rows = vehicle.fade_rows(temperatures=tuple(args.temperature), pad_mus=tuple(args.mu),
                             grade_pct=args.grade, mass_kg=args.mass, wheel_radius_m=args.wheel,
                             disc_radius_m=args.disc)
    if args.json:
        print(jsonout.dumps(rows, indent=1))
        return rows
    print(vehicle.fade_markdown(rows))
    return rows


def cmd_assumptions(args):
    """Move each vehicle assumption on its own and say what it costs the car."""
    with open(args.fit) as fh:
        rows = json.load(fh)["rows"]
    if not 0 <= args.rank < len(rows):
        raise SystemExit("rank %d out of range: %d groups in %s" % (args.rank, len(rows), args.fit))
    best = rows[args.rank]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    base = {"battery_v": args.battery, "gear_ratio": args.gear,
            "wheel_radius_m": args.wheel, "mass_kg": args.mass,
            "current_limit_a": args.current, "target_speed_mps": args.target,
            "crr": 0.02, "cd": 0.9, "area_m2": 0.05,
            "drivetrain_eff": 0.9, "traction_mu": 0.9}
    rep = vehicle.assumption_sweep(motor, base, factors=(-args.factor, args.factor))
    if args.json:
        print(jsonout.dumps(rep, indent=1))
        return rep
    print(vehicle.assumption_markdown(rep))
    print("")
    print("Rolling resistance, drag, area, drivetrain efficiency and traction are all assumptions; "
          "none of them was measured on a car. `sensitivity` does the same for the fit's own error.")
    return rep


def cmd_inertia(args):
    """What the rotating parts would cost the launch if they had to be spun up."""
    with open(args.fit) as fh:
        rows = json.load(fh)["rows"]
    if not 0 <= args.rank < len(rows):
        raise SystemExit("rank %d out of range: %d groups in %s" % (args.rank, len(rows), args.fit))
    best = rows[args.rank]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    base = {"battery_v": args.battery, "gear_ratio": args.gear,
            "wheel_radius_m": args.wheel, "mass_kg": args.mass,
            "current_limit_a": args.current, "target_speed_mps": args.target,
            "crr": 0.02, "cd": 0.9, "area_m2": 0.05,
            "drivetrain_eff": 0.9, "traction_mu": 0.9}
    rep = vehicle.inertia_sweep(motor, base, wheel_inertia_kgm2=args.wheel_inertia,
                                driven_wheels=args.driven_wheels)
    if args.json:
        print(jsonout.dumps(rep, indent=1))
        return rep
    print(vehicle.inertia_markdown(rep))
    return rep


def cmd_sensitivity(args):
    """Push the fit's own uncertainty through the vehicle simulation."""
    with open(args.fit) as fh:
        rows = json.load(fh)["rows"]
    if not 0 <= args.rank < len(rows):
        raise SystemExit("rank %d out of range: %d groups in %s" % (args.rank, len(rows), args.fit))
    row = dict(rows[args.rank])
    row["rank"] = args.rank
    car = {k: v for k, v in (("battery_v", args.battery), ("gear_ratio", args.gear),
                             ("wheel_radius_m", args.wheel), ("mass_kg", args.mass),
                             ("current_limit_a", args.current),
                             ("target_speed_mps", args.target)) if v is not None}
    try:
        rep = sensitivity.report(row, **car)
    except ValueError as e:
        raise SystemExit(f"cannot run sensitivity: {e}") from None
    if args.json:
        print(jsonout.dumps(rep, indent=1))
        return rep
    print(sensitivity.to_markdown(rep))
    return rep


def cmd_audit(args):
    """Per-motor table of the numbers that decide whether a fitted motor is usable."""
    with open(args.fit) as fh:
        rows = json.load(fh)["rows"]
    if args.json:
        print(jsonout.dumps({"groups": audit.table(rows), "funnel": audit.funnel(rows),
                          "evidence": audit.evidence(rows)}, indent=1))
        return None
    print(audit.to_markdown(rows))
    return None


def cmd_gear(args):
    """The gear question backwards: which ratios reach the target speed."""
    with open(args.fit) as fh:
        rows = json.load(fh)["rows"]
    if args.rank >= len(rows):
        raise SystemExit("rank %d out of range: %d groups in %s" % (args.rank, len(rows), args.fit))
    row = rows[args.rank]
    motor = {"Ke": row["Ke"], "R_ohm": row["R_mohm"] / 1000.0}
    car = {k: v for k, v in (("battery_v", args.battery), ("wheel_radius_m", args.wheel),
                             ("mass_kg", args.mass), ("current_limit_a", args.current)) if v is not None}
    reps = []
    for target in args.target:
        rep = gearing.reach(motor, target, **car)
        reps.append(rep)
        if args.json:
            continue
        g = audit.group(row)
        verdict = ("This group clears every bar in the audit, so the answer rests on a model this "
                   "package would quote." if g["passes"] else
                   "This group fails the audit on %s, so the ratio above rests on a model this "
                   "package would not quote a car number from." % ", ".join(
                       SHORT_BAR.get(b, b) for b in list(g["fails"]) + list(g["unmeasured"])))
        print(gearing.to_markdown(rep, row["motor"], verdict=verdict))
        print("")
    if args.json:
        print(jsonout.dumps(reps, indent=1))
    return reps


def cmd_pick(args):
    """Which fitted motors reach a target speed at this gear, and which fits are worth trusting."""
    with open(args.fit) as fh:
        rows = json.load(fh)["rows"]
    car = {k: v for k, v in (("battery_v", args.battery), ("wheel_radius_m", args.wheel),
                             ("mass_kg", args.mass), ("current_limit_a", args.current))
           if v is not None}
    rep = pick.pick(rows, args.target, args.gear, **car)
    if args.json:
        print(jsonout.dumps(rep, indent=1))
        return rep
    print(pick.to_markdown(rep, show=args.show))
    return rep


def cmd_sim(args):
    with open(args.fit, ) as fh:
        doc = json.load(fh)
    best = doc["rows"][args.rank]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    therm = None
    if args.thermal:
        therm = {"rth_k_per_w": args.rth, "cth_j_per_k": args.cth,
                 "rth_wc_k_per_w": args.rth_wc, "cth_case_j_per_k": args.cth_case,
                 "t_amb_c": args.ambient, "t_max_c": args.tmax}
    res = vehicle.simulate(motor, battery_v=args.battery, gear_ratio=args.gear,
                           wheel_radius_m=args.wheel, mass_kg=args.mass,
                           current_limit_a=args.current, target_speed_mps=args.target,
                           t_end=args.t_end, grade_pct=args.grade, thermal=therm,
                           foldback=args.foldback, foldback_tau_s=args.foldback_tau,
                           foldback_release_k=args.foldback_release,
                           pack_resistance_ohm=args.pack_resistance / 1000.0,
                           rotor_inertia_kgm2=args.rotor_inertia,
                           wheel_inertia_kgm2=args.wheel_inertia,
                           driven_wheels=args.driven_wheels)
    os.makedirs(args.out, exist_ok=True)
    sim_name = "thermal_sim.json" if therm else "vehicle_sim.json"
    with open(os.path.join(args.out, sim_name), "w") as fh:
        jsonout.dump({"motor": best["motor"], "result": res}, fh, indent=1)
    tr = res["trace"]
    # the speed plot belongs to the plain vehicle run. A thermal run is a different question at
    # different parameters, and writing it here overwrote the figure the vehicle section shows.
    if tr and not therm:
        fig, ax = plt.subplots(figsize=(7, 4))
        ax.plot([p["t"] for p in tr], [p["v"] * 3.6 for p in tr], color="#0b7285")
        ax.set_xlabel("time (s)")
        ax.set_ylabel("speed (km/h)")
        ax.set_title("simulated, not validated: " + best["motor"])
        fig.tight_layout()
        fig.savefig(os.path.join(args.out, "vehicle_plot.png"), dpi=130)
        plt.close(fig)
    if therm and tr:
        fig, ax = plt.subplots(figsize=(7.4, 4))
        ax.plot([p["t"] for p in tr], [p["i"] for p in tr], color="#0b7285", label="current (A)")
        ax.axhline(res["continuous_current_a"], color="#e8590c", ls="--", lw=1.2,
                   label="continuous rating %.1f A" % res["continuous_current_a"])
        ax.set_xlabel("time (s)")
        ax.set_ylabel("current (A)")
        ax.set_ylim(0, max(args.current * 1.1, 1.0))
        ax2 = ax.twinx()
        ax2.plot([p["t"] for p in tr], [p["tw"] for p in tr], color="#c2255c",
                 label="winding (%d C assumed path)" % args.tmax)
        ax2.axhline(args.tmax, color="#c2255c", ls=":", lw=1)
        ax2.set_ylabel("winding temperature (C)")
        over = res["overheat_at_s"]
        if over is not None:
            ax2.annotate("passes %d C at %.0f s" % (args.tmax, over), xy=(over, args.tmax),
                         xytext=(over * 0.45, args.tmax * 0.72),
                         arrowprops=dict(arrowstyle="->", color="#c2255c", lw=1),
                         color="#c2255c", fontsize=9)
        ax.set_title("%g%% grade, %g kg, %g A limit: winding is a model, not a reading"
                     % (args.grade, args.mass, args.current), fontsize=10)
        h1, l1 = ax.get_legend_handles_labels()
        h2, l2 = ax2.get_legend_handles_labels()
        ax.legend(h1 + h2, l1 + l2, loc="upper center", bbox_to_anchor=(0.5, -0.16),
                  ncol=3, fontsize=8, frameon=False)
        fig.tight_layout()
        fig.savefig(os.path.join(args.out, "thermal_sim.png"), dpi=130)
        plt.close(fig)
    if therm:
        cont = res["continuous_current_a"]
        over = res["overheat_at_s"]
        print("")
        if args.rth_wc > 0.0 and args.cth_case > 0.0:
            print("Winding starts at %.0f C on %.1f K/W to a case at %.0f C with %.1f J/K of its "
                  "own, the case %.1f K/W to ambient, %.1f J/K of winding, limit %.0f C. Both "
                  "resistances and both capacities are assumed."
                  % (args.ambient, args.rth_wc, args.ambient, args.cth_case, args.rth, args.cth,
                     args.tmax))
        else:
            print("Winding starts at %.0f C, thermal resistance %.1f K/W and %.1f J/K assumed, "
                  "limit %.0f C." % (args.ambient, args.rth, args.cth, args.tmax))
        print("Continuous current for this motor (hot resistance): %.1f A. The run asks for %.1f A."
              % (cont, args.current))
        if over is None:
            print("The winding stays under the limit for the whole %.0f s run: ends at %.1f C."
                  % (args.t_end, res["winding_temp_c_end"]))
        else:
            print("The winding passes %.0f C at %.1f s and ends at %.1f C. That is a model "
                  "output from an assumed thermal path, not a measurement."
                  % (args.tmax, over, res["winding_temp_c_end"]))
        if args.foldback:
            plain = vehicle.simulate(motor, battery_v=args.battery, gear_ratio=args.gear,
                                     wheel_radius_m=args.wheel, mass_kg=args.mass,
                                     current_limit_a=args.current, target_speed_mps=args.target,
                                     t_end=args.t_end, grade_pct=args.grade, thermal=therm,
                                     foldback=False)
            if res["foldback_at_s"] is None:
                print("Fold-back never engages: the winding stays under the limit, so the drive "
                      "limit is the whole story and this run is the same as without it.")
            else:
                print("Fold-back engages at %.1f s: the drive holds %.1f A, the continuous rating, "
                      "instead of the %.1f A asked for."
                      % (res["foldback_at_s"], res["current_after_foldback_a"], args.current))
                print("Peak speed %.1f km/h, final %.1f km/h%s. Without fold-back the same run ends "
                      "at %.1f km/h with the winding at %.1f C."
                      % (res["peak_speed_kmh"], res["simulated_top_speed_kmh"],
                         ", i.e. it slides back to a stop" if res["stalled"] else "",
                         plain["simulated_top_speed_kmh"], plain["winding_temp_c_max"]))
    print(jsonout.dumps({k: v for k, v in res.items() if k != "trace"}, indent=1))


def cmd_foldback(args):
    """The same thermal run under each protection, so the overshoot is a number."""
    with open(args.fit) as fh:
        rows = json.load(fh)["rows"]
    best = rows[args.rank]
    motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
    therm = {"rth_k_per_w": args.rth, "cth_j_per_k": args.cth, "t_amb_c": args.ambient,
             "t_max_c": args.tmax}
    rep = vehicle.foldback_compare(motor, battery_v=args.battery, gear_ratio=args.gear,
                                   wheel_radius_m=args.wheel, mass_kg=args.mass,
                                   current_limit_a=args.current, target_speed_mps=args.target,
                                   t_end=args.t_end, grade_pct=args.grade, thermal=therm)
    if args.json:
        print(jsonout.dumps(rep, indent=1))
        return rep
    print(vehicle.foldback_compare_markdown(rep))
    return rep


def cmd_thermal(args):
    """The current a winding can hold, from the measured resistance and an assumed thermal path."""
    with open(args.fit) as fh:
        rows = json.load(fh)["rows"]
    table = thermal.table(rows, rth_k_per_w=args.rth, t_amb_c=args.ambient,
                          t_max_c=args.tmax, top=args.top, peak_a=args.peak)
    print(thermal.to_markdown(table, args.rth, args.ambient, args.tmax, peak_a=args.peak))
    tau = thermal.thermal_time_constant(args.rth, args.cth)
    print("")
    print("Thermal time constant %.1f s (%.1f K/W into %.1f J/K), so a short burst heats "
          "much less than the steady state above." % (tau, args.rth, args.cth))
    print("Resistance is measured; the thermal path is assumed. Copper gains 0.4% per degree, "
          "so the hot column is the self-consistent one.")
    if args.json:
        print(jsonout.dumps(table, indent=1))
    return table


def build_parser():
    """The whole CLI, in one place, so a test can check the flags the README names exist."""
    p = argparse.ArgumentParser(prog="drivelab")
    sub = p.add_subparsers(dest="cmd", required=True)
    sn = sub.add_parser("sensitivity", help="how far the fit's own error moves the car numbers")
    sn.add_argument("--fit", default="results/fit_results.json")
    sn.add_argument("--rank", type=int, default=0)
    sn.add_argument("--battery", type=float, default=None)
    sn.add_argument("--gear", type=float, default=None)
    sn.add_argument("--wheel", type=float, default=None)
    sn.add_argument("--mass", type=float, default=None)
    sn.add_argument("--current", type=float, default=None)
    sn.add_argument("--target", type=float, default=None)
    sn.add_argument("--json", action="store_true")
    sn.set_defaults(func=cmd_sensitivity)

    asm = sub.add_parser("assumptions", help="how far each vehicle assumption moves the car")
    asm.add_argument("--fit", default="results/fit_results.json")
    asm.add_argument("--rank", type=int, default=0)
    asm.add_argument("--battery", type=float, default=11.1)
    asm.add_argument("--gear", type=float, default=6.0)
    asm.add_argument("--wheel", type=float, default=0.035)
    asm.add_argument("--mass", type=float, default=1.2)
    asm.add_argument("--current", type=float, default=30.0)
    asm.add_argument("--target", type=float, default=10.0)
    asm.add_argument("--factor", type=float, default=0.2,
                     help="how far to move each assumption, as a fraction")
    asm.add_argument("--json", action="store_true")
    asm.set_defaults(func=cmd_assumptions)

    ine = sub.add_parser("inertia", help="what spinning up the rotor and wheels would cost")
    ine.add_argument("--fit", default="results/fit_results.json")
    ine.add_argument("--rank", type=int, default=0)
    ine.add_argument("--battery", type=float, default=11.1)
    ine.add_argument("--gear", type=float, default=6.0)
    ine.add_argument("--wheel", type=float, default=0.035)
    ine.add_argument("--mass", type=float, default=1.2)
    ine.add_argument("--current", type=float, default=30.0)
    ine.add_argument("--target", type=float, default=10.0)
    ine.add_argument("--wheel-inertia", type=float, default=1e-5,
                     help="inertia of one wheel, kg m2 (assumed)")
    ine.add_argument("--driven-wheels", type=int, default=2)
    ine.add_argument("--json", action="store_true")
    ine.set_defaults(func=cmd_inertia)

    bk = sub.add_parser("brake", help="what a brake would have to hold, which the drive should not")
    bk.add_argument("--mass", type=float, default=6.0)
    bk.add_argument("--wheel", type=float, default=0.035)
    bk.add_argument("--disc", type=float, default=vehicle.BRAKE_DISC_RADIUS_M)
    bk.add_argument("--mu", type=float, nargs="+", default=list(vehicle.BRAKE_PAD_MU))
    bk.add_argument("--grades", type=float, nargs="+", default=[0.0, 10.0, 20.0, 30.0, 40.0])
    bk.add_argument("--json", action="store_true")
    bk.set_defaults(func=cmd_brake)

    br = sub.add_parser("brake-release", help="what a brake's release time costs a hill start")
    br.add_argument("--fit", default="results/fit_results.json")
    br.add_argument("--rank", type=int, default=0)
    br.add_argument("--battery", type=float, default=7.4)
    br.add_argument("--gear", type=float, default=8.0)
    br.add_argument("--wheel", type=float, default=0.035)
    br.add_argument("--mass", type=float, default=6.0)
    br.add_argument("--current", type=float, default=30.0)
    br.add_argument("--grade", type=float, default=30.0)
    br.add_argument("--mu", type=float, default=0.35, help="pad coefficient, assumed")
    br.add_argument("--tau", type=float, nargs="+", default=list(vehicle.BRAKE_RELEASE_TAUS),
                    help="release time constants, s - no brake here is a part, so these are a sweep")
    br.add_argument("--dead", type=float, default=vehicle.BRAKE_RELEASE_DEAD_S,
                    help="dead time before the clamp starts to fall, s")
    br.add_argument("--factor", type=float, nargs="+",
                    default=list(vehicle.BRAKE_RELEASE_FACTORS),
                    help="the drive's current as a multiple of the current the grade needs")
    br.add_argument("--json", action="store_true")
    br.set_defaults(func=cmd_brake_release)

    ba = sub.add_parser("brake-axle",
                        help="which axle runs out of grip first, and the bias that keeps both off it")
    ba.add_argument("--grades", type=float, nargs="+", default=[0.0, 10.0, 20.0, 30.0, 40.0])
    ba.add_argument("--bias", type=float, nargs="+", default=list(vehicle.BRAKE_BIASES))
    ba.add_argument("--mass", type=float, default=6.0)
    ba.add_argument("--wheelbase", type=float, default=vehicle.WHEELBASE_M)
    ba.add_argument("--cog", type=float, default=vehicle.COG_HEIGHT_M)
    ba.add_argument("--front", type=float, default=vehicle.FRONT_AXLE_SHARE)
    ba.add_argument("--tyre-mu", type=float, default=vehicle.TYRE_MU)
    ba.add_argument("--json", action="store_true")
    ba.set_defaults(func=cmd_brake_axle)

    bf = sub.add_parser("brake-fade", help="what a pad that fades costs in clamp force")
    bf.add_argument("--temperature", type=float, nargs="+",
                    default=[20.0, 150.0, 250.0, 400.0, 600.0])
    bf.add_argument("--mu", type=float, nargs="+", default=list(vehicle.BRAKE_PAD_MU))
    bf.add_argument("--grade", type=float, default=40.0)
    bf.add_argument("--mass", type=float, default=6.0)
    bf.add_argument("--wheel", type=float, default=0.035)
    bf.add_argument("--disc", type=float, default=vehicle.BRAKE_DISC_RADIUS_M)
    bf.add_argument("--json", action="store_true")
    bf.set_defaults(func=cmd_brake_fade)
    bd = sub.add_parser("brake-descent",
                        help="how hot a descent makes the disc, which is what fade needs")
    bd.add_argument("--drop", type=float, nargs="+", default=[10.0, 50.0, 200.0, 1000.0])
    bd.add_argument("--grade", type=float, default=40.0)
    bd.add_argument("--mass", type=float, default=6.0)
    bd.add_argument("--capacity", type=float, default=vehicle.DISC_HEAT_CAPACITY_J_PER_K)
    bd.add_argument("--share", type=float, default=vehicle.DISC_ENERGY_SHARE)
    bd.add_argument("--json", action="store_true")
    bd.set_defaults(func=cmd_brake_descent)

    hd = sub.add_parser("hold", help="what it takes to hold the car still on a grade")
    hd.add_argument("--fit", default="results/fit_results.json")
    hd.add_argument("--rank", type=int, default=0)
    hd.add_argument("--battery", type=float, default=11.1)
    hd.add_argument("--gear", type=float, default=6.0)
    hd.add_argument("--wheel", type=float, default=0.035)
    hd.add_argument("--mass", type=float, default=6.0)
    hd.add_argument("--current", type=float, default=30.0)
    hd.add_argument("--grades", type=float, nargs="+", default=[0.0, 10.0, 20.0, 30.0, 40.0])
    hd.add_argument("--rth", type=float, default=2.0,
                    help="winding-to-ambient thermal resistance, K/W - assumed, and the hold time "
                         "is a function of it")
    hd.add_argument("--cth", type=float, default=8.0,
                    help="winding thermal capacity, J/K - assumed, and the hold time is a function of it")
    hd.add_argument("--json", action="store_true")
    hd.set_defaults(func=cmd_hold)

    tc = sub.add_parser("thermal-chain", help="where the thermal capacity sits, at fixed totals")
    tc.add_argument("--r-mohm", type=float, default=60.0, help="winding resistance, mOhm")
    tc.add_argument("--current", type=float, default=30.0, help="current held, A")
    tc.add_argument("--json", action="store_true")
    tc.set_defaults(func=cmd_thermal_chain)

    hs = sub.add_parser("hold-sag", help="how much pack resistance breaks the hold on a grade")
    hs.add_argument("--fit", default="results/fit_results.json")
    hs.add_argument("--rank", type=int, default=0)
    hs.add_argument("--battery", type=float, default=11.1)
    hs.add_argument("--gear", type=float, default=6.0)
    hs.add_argument("--wheel", type=float, default=0.035)
    hs.add_argument("--mass", type=float, default=6.0)
    hs.add_argument("--current", type=float, default=30.0)
    hs.add_argument("--grade", type=float, default=30.0)
    hs.add_argument("--json", action="store_true")
    hs.set_defaults(func=cmd_hold_sag)

    sp = sub.add_parser("spread", help="what unit-to-unit variation in the motor does to the car")
    sp.add_argument("--fit", default="results/fit_results.json")
    sp.add_argument("--rank", type=int, default=0)
    sp.add_argument("--battery", type=float, default=11.1)
    sp.add_argument("--gear", type=float, default=6.0)
    sp.add_argument("--wheel", type=float, default=0.035)
    sp.add_argument("--mass", type=float, default=1.2)
    sp.add_argument("--current", type=float, default=30.0)
    sp.add_argument("--target", type=float, default=10.0)
    sp.add_argument("--units", type=int, default=200)
    sp.add_argument("--seed", type=int, default=0)
    sp.add_argument("--r-tol", type=float, default=vehicle.SPREAD_R_PCT,
                    help="unit-to-unit tolerance on resistance, as a fraction (assumed)")
    sp.add_argument("--ke-tol", type=float, default=vehicle.SPREAD_KE_PCT,
                    help="unit-to-unit tolerance on Ke, as a fraction (assumed)")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(func=cmd_spread)

    sps = sub.add_parser("spread-shape",
                         help="the same tolerance drawn three ways: uniform, truncated normal, corners")
    sps.add_argument("--fit", default="results/fit_results.json")
    sps.add_argument("--rank", type=int, default=0)
    sps.add_argument("--battery", type=float, default=11.1)
    sps.add_argument("--gear", type=float, default=6.0)
    sps.add_argument("--wheel", type=float, default=0.035)
    sps.add_argument("--mass", type=float, default=1.2)
    sps.add_argument("--current", type=float, default=30.0)
    sps.add_argument("--target", type=float, default=10.0)
    sps.add_argument("--units", type=int, default=200)
    sps.add_argument("--seed", type=int, default=0)
    sps.add_argument("--r-tol", type=float, default=vehicle.SPREAD_R_PCT)
    sps.add_argument("--ke-tol", type=float, default=vehicle.SPREAD_KE_PCT)
    sps.add_argument("--json", action="store_true")
    sps.set_defaults(func=cmd_spread_shape)
    el = sub.add_parser("esc-loss", help="what the drive's own losses cost the car")
    el.add_argument("--fit", default="results/fit_results.json")
    el.add_argument("--rank", type=int, default=0)
    el.add_argument("--battery", type=float, default=11.1)
    el.add_argument("--gear", type=float, default=6.0)
    el.add_argument("--wheel", type=float, default=0.035)
    el.add_argument("--mass", type=float, default=1.2)
    el.add_argument("--current", type=float, default=30.0)
    el.add_argument("--target", type=float, default=10.0)
    el.add_argument("--efficiencies", type=float, nargs="+",
                    default=list(vehicle.ESC_EFFICIENCIES))
    el.add_argument("--esc-rdson", type=float, nargs="+", default=None,
                    help="price the drive as a series resistance instead, ohm: the conduction loss "
                         "where it physically sits, against the constant-efficiency model")
    el.add_argument("--switch-edges", action="store_true",
                    help="switching loss against duty at a fixed mean current: the table that shows "
                         "this model has no duty dependence, and why a real bridge does")
    el.add_argument("--switch-hz-edges", type=float, default=20000.0,
                    help="switching frequency for --switch-edges, Hz")
    el.add_argument("--esc-dead-time", type=float, default=None,
                    help="price the dead interval's own conduction, s: the diode carries the current "
                         "for 2*t_dead of every period, which is a constant drop of diode_v*2*t_dead*f")
    el.add_argument("--esc-diode-v", type=float, default=vehicle.DIODE_DROP_V,
                    help="forward drop of the diode that carries the current during the dead time, V")
    el.add_argument("--esc-drop", type=float, nargs="+", default=None,
                    help="price the drive's forward drop, volts: a constant voltage in series, which "
                         "is the one drive loss that does not shrink as the current falls")
    el.add_argument("--switch-hz", type=float, nargs="+", default=None,
                    help="price the bridge's switching loss at these PWM frequencies, Hz, with "
                         "--switch-s: the term that is proportional to bus voltage and current, so "
                         "it lands as a bus scale and the table prints the efficiency it is worth")
    el.add_argument("--switch-s", type=float, default=60e-9,
                    help="combined rise and fall time of one edge, s (assumed: 60 ns is a slow "
                         "30 A MOSFET behind a plain gate driver)")
    el.add_argument("--json", action="store_true")
    el.set_defaults(func=cmd_esc_loss)

    qr = sub.add_parser("qrr", help="reverse recovery, the edge loss that does not fall with the current")
    qr.add_argument("--qrr", type=float, nargs="+", default=[0.0, 25e-9, 50e-9, 100e-9, 200e-9],
                    help="recovery charges to price, coulomb")
    qr.add_argument("--current", type=float, default=30.0, help="mean current for the first table, A")
    qr.add_argument("--currents", type=float, nargs="+", default=[1.0, 2.5, 5.0, 10.0, 30.0],
                    help="currents for the second table, A")
    qr.add_argument("--switch-hz-edges", type=float, default=20000.0)
    qr.add_argument("--switch-s", type=float, default=60e-9)
    qr.add_argument("--battery", type=float, default=11.1)
    qr.add_argument("--json", action="store_true")
    qr.set_defaults(func=cmd_qrr)
    cs = sub.add_parser("coss", help="output capacitance, the edge loss that goes as the square of the bus")
    cs.add_argument("--coss", type=float, nargs="+",
                    default=[0.5e-9, 1e-9, 2e-9, 5e-9, 10e-9],
                    help="output capacitances to price, farad")
    cs.add_argument("--current", type=float, default=30.0, help="mean current for the first table, A")
    cs.add_argument("--currents", type=float, nargs="+", default=[0.5, 1.0, 2.5, 5.0, 10.0, 30.0],
                    help="currents for the second table, A")
    cs.add_argument("--buses", type=float, nargs="+", default=[7.4, 11.1, 14.8, 22.2, 25.2],
                    help="bus voltages for the third table, V")
    cs.add_argument("--switch-hz-edges", type=float, default=20000.0)
    cs.add_argument("--switch-s", type=float, default=60e-9)
    cs.add_argument("--battery", type=float, default=11.1)
    cs.add_argument("--json", action="store_true")
    cs.set_defaults(func=cmd_coss)
    rp = sub.add_parser("ripple", help="the copper loss the mean current does not charge")
    rp.add_argument("--resistance", type=float, default=0.05, help="winding resistance, ohm")
    rp.add_argument("--rth", type=float, default=2.0, help="winding-to-ambient resistance, K/W")
    rp.add_argument("--battery", type=float, default=11.1, help="bus voltage, V")
    rp.add_argument("--inductance", type=float, default=10e-6, help="winding inductance, H")
    rp.add_argument("--switch-hz", type=float, default=20000.0, dest="switch_hz")
    rp.add_argument("--current", type=float, nargs="+", default=[2.5, 5.0, 10.0, 30.0])
    rp.add_argument("--duty", type=float, nargs="+", default=[0.1, 0.25, 0.5, 0.9])
    rp.add_argument("--json", action="store_true")
    rp.set_defaults(func=cmd_ripple)

    rb = sub.add_parser("rollback", help="what the car does once the drive lets go of the hill")
    rb.add_argument("--grade", type=float, nargs="+", default=[0.0, 1.0, 2.0, 5.0, 15.0, 30.0],
                    help="grades, percent")
    rb.add_argument("--mass", type=float, default=6.0)
    rb.add_argument("--crr", type=float, default=0.02)
    rb.add_argument("--speed", type=float, nargs="+", default=[1.0, 3.0],
                    help="speeds to time the roll-back to, m/s")
    rb.add_argument("--json", action="store_true")
    rb.set_defaults(func=cmd_rollback)

    dm = sub.add_parser("dcm", help="where the drive leaves continuous conduction")
    dm.add_argument("--duty", type=float, nargs="+", default=[0.1, 0.25, 0.5, 0.75, 0.9],
                    help="duties to price")
    dm.add_argument("--inductance", type=float, default=10e-6,
                    help="winding inductance, H (the supplied number this turns on)")
    dm.add_argument("--half-inductance", type=float, default=5e-6,
                    help="the second inductance column, H")
    dm.add_argument("--switch-hz", type=float, default=20000.0)
    dm.add_argument("--battery", type=float, default=11.1)
    dm.add_argument("--current", type=float, default=2.5,
                    help="the current to compare the boundary with, A")
    dm.add_argument("--json", action="store_true")
    dm.set_defaults(func=cmd_dcm)
    ed = sub.add_parser("esc-duty", help="the drive's losses across the duty range")
    ed.add_argument("--current", type=float, default=30.0)
    ed.add_argument("--battery", type=float, default=11.1)
    ed.add_argument("--duty", type=float, nargs="+", default=[0.1, 0.3, 0.5, 0.7, 0.9])
    ed.add_argument("--switch-hz-edges", type=float, default=20000.0)
    ed.add_argument("--switch-s", type=float, default=60e-9)
    ed.add_argument("--esc-rdson", type=float, default=vehicle.ESC_RDS_ON_OHM,
                    help="one device's on-resistance, ohm")
    ed.add_argument("--esc-diode-v", type=float, default=vehicle.DIODE_DROP_V,
                    help="body-diode drop for the non-synchronous table, V")
    ed.add_argument("--json", action="store_true")
    ed.set_defaults(func=cmd_esc_duty)

    a = sub.add_parser("audit", help="which fitted groups are usable, and which bars say so")
    a.add_argument("--fit", default="results/fit_results.json")
    a.add_argument("--json", action="store_true")
    a.set_defaults(func=cmd_audit)
    f = sub.add_parser("fit", help="fit motor models to measured bench data")
    f.add_argument("--data", required=True, help="path to FPV-DB motors.json")
    f.add_argument("--out", default="results")
    f.add_argument("--accept-new-data", action="store_true",
                   help="fit a dataset whose hash is not the one the report on disk carries")
    f.add_argument("--one-voltage", action="store_true",
                   help="keep only the dominant battery voltage in each group, the pooling "
                        "analysis says a spread of voltages is what one lumped model cannot span")
    f.set_defaults(func=cmd_fit)
    g = sub.add_parser("gear", help="which gear ratios reach a target speed, and the fastest one")
    g.add_argument("--fit", default="results/fit_results.json")
    g.add_argument("--rank", type=int, default=0)
    g.add_argument("--target", type=float, nargs="+", default=[40.0], help="target speed, km/h")
    g.add_argument("--battery", type=float, default=None)
    g.add_argument("--wheel", type=float, default=None)
    g.add_argument("--mass", type=float, default=None)
    g.add_argument("--current", type=float, default=None)
    g.add_argument("--json", action="store_true")
    g.set_defaults(func=cmd_gear)

    pk = sub.add_parser("pick", help="which fitted motors reach a target speed at a given gear, "
                                     "ranked by how good their fit is")
    pk.add_argument("--fit", default="results/fit_results.json")
    pk.add_argument("--target", type=float, default=60.0, help="target speed, km/h")
    pk.add_argument("--gear", type=float, default=2.0)
    pk.add_argument("--show", type=int, default=8, help="how many motors to list")
    pk.add_argument("--battery", type=float, default=None)
    pk.add_argument("--wheel", type=float, default=None)
    pk.add_argument("--mass", type=float, default=None)
    pk.add_argument("--current", type=float, default=None)
    pk.add_argument("--json", action="store_true")
    pk.set_defaults(func=cmd_pick)

    vp = sub.add_parser("v0", help="what the fitted voltage offset would do to the car")
    vp.add_argument("--fit", default="results/fit_results.json")
    vp.add_argument("--show", type=int, default=6, help="how many motors to list")
    vp.add_argument("--json", action="store_true")
    vp.set_defaults(func=cmd_v0)

    la = sub.add_parser("launch", help="where a launch spends its time: tyre or motor")
    la.add_argument("--fit", default="results/fit_results.json")
    la.add_argument("--rank", type=int, default=0)
    la.add_argument("--battery", type=float, default=11.1)
    la.add_argument("--gear", type=float, default=6.0)
    la.add_argument("--wheel", type=float, default=0.035)
    la.add_argument("--mass", type=float, default=1.2)
    la.add_argument("--current", type=float, default=30.0)
    la.add_argument("--target", type=float, default=10.0)
    la.add_argument("--mus", type=float, nargs="+", default=[0.7, 0.9, 1.1],
                    help="traction coefficients to run")
    la.add_argument("--json", action="store_true")
    la.set_defaults(func=cmd_launch)

    mg = sub.add_parser("magnet", help="the same car with the magnet at temperature")
    mg.add_argument("--fit", default="results/fit_results.json")
    mg.add_argument("--rank", type=int, default=0)
    mg.add_argument("--temps", type=float, nargs="+", default=[25.0, 80.0, 120.0])
    mg.add_argument("--battery", type=float, default=11.1)
    mg.add_argument("--gear", type=float, default=6.0)
    mg.add_argument("--wheel", type=float, default=0.035)
    mg.add_argument("--mass", type=float, default=1.2)
    mg.add_argument("--current", type=float, default=30.0)
    mg.add_argument("--target", type=float, default=10.0)
    mg.add_argument("--json", action="store_true")
    mg.set_defaults(func=cmd_magnet)
    mc = sub.add_parser("magnet-coupled",
                        help="the magnet at the winding's own temperature, protection on and off")
    mc.add_argument("--fit", default="results/fit_results.json")
    mc.add_argument("--rank", type=int, default=0)
    mc.add_argument("--battery", type=float, default=11.1)
    mc.add_argument("--gear", type=float, default=6.0)
    mc.add_argument("--wheel", type=float, default=0.035)
    mc.add_argument("--current", type=float, default=30.0)
    mc.add_argument("--target", type=float, default=10.0)
    mc.add_argument("--json", action="store_true")
    mc.set_defaults(func=cmd_magnet_coupled)

    rn = sub.add_parser("rotor-node",
                        help="where the magnet sits when the rotor has a thermal path of its own")
    rn.add_argument("--fit", default="results/fit_results.json")
    rn.add_argument("--rank", type=int, default=0)
    rn.add_argument("--battery", type=float, default=11.1)
    rn.add_argument("--gear", type=float, default=6.0)
    rn.add_argument("--wheel", type=float, default=0.035)
    rn.add_argument("--current", type=float, default=30.0)
    rn.add_argument("--target", type=float, default=10.0)
    rn.add_argument("--json", action="store_true")
    rn.set_defaults(func=cmd_rotor_node)

    s = sub.add_parser("sim", help="simulate a vehicle from a fitted motor")
    s.add_argument("--fit", default="results/fit_results.json")
    s.add_argument("--rank", type=int, default=0)
    s.add_argument("--battery", type=float, default=7.4)
    s.add_argument("--gear", type=float, default=8.0)
    s.add_argument("--wheel", type=float, default=0.035)
    s.add_argument("--mass", type=float, default=1.2)
    s.add_argument("--current", type=float, default=25.0)
    s.add_argument("--target", type=float, default=20.0)
    s.add_argument("--t-end", type=float, default=60.0, help="run length, s")
    s.add_argument("--pack-resistance", type=float, default=0.0,
                   help="pack plus wiring resistance, mOhm, so the bus sags under load (assumed)")
    s.add_argument("--rotor-inertia", type=float, default=0.0,
                   help="rotor inertia referred to the motor shaft, kg m2 (assumed); the gear "
                        "ratio squares it when it is referred to the wheel axle")
    s.add_argument("--wheel-inertia", type=float, default=0.0,
                   help="inertia of one driven wheel, kg m2 (assumed)")
    s.add_argument("--driven-wheels", type=int, default=2,
                   help="how many wheels carry the wheel inertia")
    s.add_argument("--grade", type=float, default=0.0, help="road grade in percent, positive uphill")
    s.add_argument("--thermal", action="store_true",
                   help="integrate the winding temperature and report when it passes the limit")
    s.add_argument("--foldback", action="store_true",
                   help="with --thermal, hold the current at the continuous rating once the winding "
                        "reaches the limit, the way a drive's protection does")
    s.add_argument("--foldback-tau", type=float, default=0.0,
                   help="with --foldback, how long the protection takes to bring the current down "
                        "to the rating, s; 0 is the instantaneous clamp")
    s.add_argument("--foldback-integral", type=float, default=0.0,
                   help="with --foldback, an integrator on the winding temperature in A per K s: "
                        "the ceiling falls while the winding is over a soft threshold and recovers "
                        "under it, instead of latching at the limit")
    s.add_argument("--foldback-release", type=float, default=0.0,
                   help="with --foldback, kelvin below the limit the winding must cool before the "
                        "current limit is released again")
    s.add_argument("--rth", type=float, default=thermal.DEFAULT_RTH_K_PER_W,
                   help="case-to-ambient thermal resistance, K/W (assumed)")
    s.add_argument("--cth", type=float, default=thermal.DEFAULT_CTH_J_PER_K,
                   help="winding thermal capacitance, J/K (assumed)")
    s.add_argument("--rth-wc", type=float, default=thermal.DEFAULT_RTH_WC_K_PER_W,
                   help="winding-to-case thermal resistance, K/W; above zero the case becomes a "
                        "second node with its own heat capacity instead of one lump (assumed)")
    s.add_argument("--cth-case", type=float, default=thermal.DEFAULT_CTH_CASE_J_PER_K,
                   help="case thermal capacitance, J/K; needs --rth-wc to do anything (assumed)")
    s.add_argument("--ambient", type=float, default=thermal.DEFAULT_T_AMB_C)
    s.add_argument("--tmax", type=float, default=thermal.DEFAULT_T_MAX_C)
    s.add_argument("--out", default="results")
    s.set_defaults(func=cmd_sim)
    fb = sub.add_parser("foldback", help="what each protection costs the same thermal run")
    fb.add_argument("--fit", default="results/fit_results.json")
    fb.add_argument("--rank", type=int, default=0)
    fb.add_argument("--battery", type=float, default=11.1)
    fb.add_argument("--gear", type=float, default=6.0)
    fb.add_argument("--wheel", type=float, default=0.035)
    fb.add_argument("--mass", type=float, default=6.0)
    fb.add_argument("--current", type=float, default=30.0)
    fb.add_argument("--target", type=float, default=10.0)
    fb.add_argument("--grade", type=float, default=30.0)
    fb.add_argument("--t-end", type=float, default=120.0)
    fb.add_argument("--rth", type=float, default=2.0)
    fb.add_argument("--cth", type=float, default=8.0)
    fb.add_argument("--ambient", type=float, default=25.0)
    fb.add_argument("--tmax", type=float, default=120.0)
    fb.add_argument("--json", action="store_true")
    fb.set_defaults(func=cmd_foldback)

    t = sub.add_parser("thermal", help="continuous current and duty cycle from the fitted resistance")
    t.add_argument("--fit", default="results/fit_results.json")
    t.add_argument("--rth", type=float, default=thermal.DEFAULT_RTH_K_PER_W,
                   help="thermal resistance, K/W (assumed, not measured)")
    t.add_argument("--cth", type=float, default=thermal.DEFAULT_CTH_J_PER_K,
                   help="thermal capacitance, J/K (assumed)")
    t.add_argument("--ambient", type=float, default=thermal.DEFAULT_T_AMB_C)
    t.add_argument("--tmax", type=float, default=thermal.DEFAULT_T_MAX_C)
    t.add_argument("--top", type=int, default=8)
    t.add_argument("--peak", type=float, default=None, help="peak current to compute a duty cycle for")
    t.add_argument("--json", action="store_true")
    t.set_defaults(func=cmd_thermal)
    return p


def main():
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
