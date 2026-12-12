# drivelab

Size an electric drivetrain from measured motor data, and see the model's error next to every number.

Status: first public release. The demo is the downloadable `demo/index.html` in this repo; there is no hosted version yet. The results in `results/` come from one run against the FPV-DB dataset snapshot of 2026-12-09.

One thing to be clear about before using it: the bench data is propellers, not wheels. The default motor in the page is the one whose bench fit was best, which is a drone motor, and a good propeller fit is not evidence that the vehicle numbers are right for a car. The vehicle half is a simulation.

`demo/index.html` is a self-contained interactive page: pick a fitted motor, move the battery, gear, wheel, mass and current-limit sliders, and read the simulated result with the motor's bench fit error shown beside it. `results/gear_sweep.gif` is a gear-ratio sweep from the same code.

## What it does, in two separate halves

1. **Measured.** Fits a lumped motor model to real bench rows (throttle, voltage, current, rpm) and scores it on a propeller that was held out of the fit. Everything in `results/fit_report.md` is measured data and a fit error.
2. **Simulated.** Takes a fitted motor and simulates a vehicle: top speed, 0-to-target time, current draw. This half is a simulation with stated assumptions and is **not validated against any real vehicle**.

The two halves are kept apart on purpose. Do not quote a simulated number as a measurement.

## Quickstart

```bash
# 1. get the data (not vendored, see data/ATTRIBUTION.md)
curl -L -o motors.json https://raw.githubusercontent.com/fpvdb/fpv-db-data/main/motors.json

# 2. fit the motor models and write the report + plots
python3 -m drivelab fit --data motors.json --out results

# 3. simulate a vehicle on the best-fitting motor
python3 -m drivelab sim --fit results/fit_results.json --battery 11.1 --gear 6 --wheel 0.035 --mass 1.2 --current 30 --target 10

# 4. tests
python3 tests/test_drivelab.py

# 5. static demo page from the result files
python3 tools/build_demo.py   # writes demo/index.html
```

Requires Python 3, numpy and matplotlib.

## Method

With the ESC duty `d = throttle/100`, per bench row:

```
V_batt * d = R * I + Ke * w  (+ V0)
```

`w` in rad/s, `Ke` in V·s/rad, `R` in ohm. For an ideal machine `Ke` is also the torque constant in N·m/A, so one fit gives the electrical and the mechanical side. `V0` is an optional fixed ESC/wiring drop; it is kept only when it improves held-out error.

`R` and `Ke` cannot be separated inside one propeller at one voltage, because current and speed are then nearly proportional. They are identified by pooling every prop and battery voltage for the same motor and KV. Validation therefore holds out an entire propeller: fit on the others, score on the one left out. A held-out prop is a harder test than a random row split.

Vehicle side: point mass, wheel radius, gear ratio, rolling resistance, aerodynamic drag, drivetrain efficiency, current limit and a traction cap `mu*m*g`. Integrated at 1 ms.

## Results from the included run (measured side)

- 76 candidate motors had bench rows; 51 had enough usable rows and more than one propeller to fit and validate. Every skip reason is counted in the report.
- median held-out speed error 10.8%
- best 0.6% (T-Motor IT'S 2306.5, KV 1750), 90th percentile 33.0%, worst 184.9%
- median fitted Kv / labelled Kv 0.92; the labelled Kv disagrees with the bench fit by more than 40% in 7 of 51 motors. Those fits are kept, because the label is marketing copy and the bench row is the measurement.
- median current error 12.5 A, which is the weak part (see Limits)
- the fit is robust (Huber reweighting), so one bad bench row cannot drag it

Simulated side, same run (clearly not a measurement): with the best-fitting motor, a 1.2 kg car on 11.1 V, gear 6, 35 mm wheels, 30 A limit, the simulation gives 37.7 km/h top speed and 1.34 s to 10 m/s.

`results/demo_screenshot.png` is a headless screenshot of `demo/index.html`; the chart labels there are still rough and the page is a draft.

Full table: `results/fit_report.md`, machine-readable: `results/fit_results.json`, plots: `results/fit_plot.png`, `results/vehicle_plot.png`.

## Limits

- **The worst group is genuinely bad.** 184.9% held-out speed error means the model is useless for that motor; it stays in the table rather than being filtered out. It happens when a motor's bench rows are internally inconsistent or cover too narrow a load range.
- **Current is not modelled well.** At low current the resistance term dominates and a small absolute error becomes a large percentage; ESC switching losses, battery sag and phase resistance change with temperature are all missing. Speed is the trustworthy output, current is indicative.
- **One load family.** The bench rows are propellers. A wheel and gearbox load the motor differently, so a fit that is good on props is not proof of a good vehicle prediction.
- **Collinear groups fail.** When a motor's rows come from one prop at one voltage, `R` and `Ke` trade off against each other and the fit can be badly wrong (the worst case above). Those rows are reported, not hidden.
- **No production spread.** One motor's bench data does not describe another unit of the same model.
- **Simulated vehicle is unvalidated.** No real vehicle, no dyno, no track time. The 0-to-target time and top speed are what the assumptions produce, nothing more.
- **No thermal model yet.** Motor heating and derating are not simulated.

## Data and licence

Data: FPV-DB open dataset, CC BY 4.0, attribution to https://fpv-db.com required. Details in `data/ATTRIBUTION.md`. The dataset is not vendored in this repo; the figures, tables and GIF here are derived from it and credit it.

Code licence: not chosen yet. Until one is added, the code is not licensed for reuse.

## Layout

```
drivelab/data.py      dataset loading and cell coercion
drivelab/fit.py       least-squares motor model, prediction, scoring, prop split
drivelab/vehicle.py   point-mass vehicle simulation
drivelab/report.py    report and plot generation
drivelab/__main__.py  CLI: fit, sim
tests/                runnable without pytest
tools/build_demo.py   generates the static demo page from results
```
