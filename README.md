<p align="center">
  <img src="docs/hero.svg" alt="drivelab: size an electric drivetrain from measured motor data" width="880">
</p>

<p align="center">
  <a href="demo/index.html"><b>Interactive demo</b></a> &nbsp;·&nbsp;
  <a href="results/fit_report.md">Full fit report</a> &nbsp;·&nbsp;
  <a href="#method">Method</a> &nbsp;·&nbsp;
  <a href="#limits">Limits</a> &nbsp;·&nbsp;
  <a href="#reproduce-it">Reproduce it</a>
</p>

<p align="center">
  <img alt="python" src="https://img.shields.io/badge/python-3.10%2B-0b7285?style=flat-square">
  <img alt="deps" src="https://img.shields.io/badge/deps-numpy%20%C2%B7%20matplotlib-0b7285?style=flat-square">
  <img alt="bench data" src="https://img.shields.io/badge/bench%20data-FPV--DB%20%C2%B7%20CC%20BY%204.0-1f6f43?style=flat-square">
  <img alt="demo" src="https://img.shields.io/badge/demo-no%20host%2C%20open%20the%20file-0d1117?style=flat-square">
  <img alt="code licence" src="https://img.shields.io/badge/code%20licence-MIT-1f6f43?style=flat-square">
  <img alt="ci" src="https://github.com/youssef-volt/drivelab/actions/workflows/ci.yml/badge.svg">
</p>

**Fit a motor model to real bench data, then size a car around the motor, with the fit's own error printed next to every number.**

drivelab does two things and refuses to blur them.

1. **Measured.** It fits a two-parameter motor model to real propeller bench rows (throttle, voltage, current, rpm), then scores that fit on a propeller that was held out of the fit. Those errors are measurements.
2. **Simulated.** It takes a fitted motor, puts it behind a gearbox and two wheels, and integrates a point-mass car. Top speed, launch time and current draw are what the assumptions produce. No part of that has been checked against a real vehicle.

|  | **Measured** | **Simulated** |
|---|---|---|
| Input | FPV-DB bench rows: throttle, volts, amps, rpm | gear ratio, wheel radius, mass, current limit, drag |
| Output | R, Ke, and the held-out error of each motor | top speed, 0 to 10 m/s, current at top speed |
| Evidence | 51 motors scored on a propeller never used in the fit | none. No car, no dyno, no track time |
| Trust it for | comparing motors, checking a datasheet | ranking drivetrain choices, not predicting a real car |

## Run it

```bash
pip install numpy matplotlib
python3 -m drivelab gear --target 30 40 50      # a gear train sized to three targets, with the margin on each
python3 tests/test_drivelab.py
```

## The demo

`demo/index.html` is a single self-contained page with no build step and no network calls. Pick one of the fitted motors, move the battery, pack-resistance, device-drop, gear, wheel, mass, rotor-inertia, current-limit and road-grade sliders, and read the simulated result with that motor's bench fit error sitting beside it. Open the file in any browser.

It also answers the question the other way round. Set a target top speed, a gear ratio and a grade, and it runs the simulation over all 51 fitted motors, lists the ones that reach it, and prints each one's held-out bench error next to the answer: a motor that reaches 40 km/h but whose model is off by 20% is a worse answer than one that reaches it with a 1% model, and the table says which is which.

A fifth card says how much of the launch the motor is not in charge of: the share of the 0-10 m/s
time the drive is asking for more force than the tyre can give. At the default car the card reads 87%,
and the package's `launch` reports the same split as 1.160 s of 1.342 s, which is 86%: the one point
between them is the page's 5 ms step against the package's 1 ms, the same difference the parity table
shows everywhere else. The page's own copy of the model is compared against the package on the
underlying quantity too, 0.003 s apart across the eighteen cars.

That table also carries the audit's verdict, because a small held-out error is not the whole story: the best-fitting motor in it fails the `Ke` bar, so its car number rests on a parameter the fit pins to worse than 10%, and the column says so in place of a tick. The motor picker shows the same verdict for whichever motor is selected, so the page never quotes a car number without saying whether the model behind it survived the audit.

The speed trace is drawn on a labelled scale: speed in km/h on the vertical axis, time in seconds on the horizontal, with the tick steps chosen from the data so a slow car and a fast one both read cleanly. `tools/make_screenshot.py` re-captures the image below from the page itself with headless Chrome, and it is step 5 of the reproduce block. Run it after any change to the page: this picture drifted once already, sitting a day behind a slider the page had gained, and a test now holds every image here to a command in that block.

The device-drop slider is the term the `esc-loss` section prices, and the two agree: at 0.7 V the page reads 35.53 km/h against 35.54 in that section's table, and at 1.4 V 33.22 against 33.24, with the 0-10 m/s time never reached in any of the four. Same car, same answer, one computed in JavaScript at a 5 ms step and one in Python at 1 ms.

The page carries its own copy of the vehicle model, because it has to run with no server. That copy is what a reader plays with, so `tools/parity_check.py` runs it in node against `drivelab.vehicle.simulate` on eighteen cars and prints both answers: across all eighteen the top speed agrees to 0.61% and the 0-10 m/s time to 0.50%, and the whole of that gap is the step size, 5 ms in the page against 1 ms in the package. The grade rows are where it shows most: a car creeping up a 25% climb is the case the coarse step handles worst, and 0.61% is that row. It is a check that the two copies are the same model, not that either one is right - nothing here has been measured on a car.

<p align="center">
  <a href="demo/index.html"><img src="results/demo_screenshot.png" alt="drivelab demo page: motor picker, sliders, speed trace, the motor search table and the measured fit table" width="760"></a>
</p>

<p align="center">
  <img src="results/gear_sweep.gif" alt="animated simulated gear-ratio sweep: top speed falls as gear ratio rises" width="820">
  <br>
  <sub>Gear ratio sweep from the same simulation: 64 km/h at gear 2, 38 km/h at the demo default of 6, 20 km/h at 12. Simulated, not validated.</sub>
</p>

## Method

<p align="center">
  <img src="docs/pipeline.svg" alt="pipeline: bench rows, design matrix, least squares fit, held-out propeller, then the simulated vehicle" width="880">
</p>

With the ESC duty `d = throttle/100`, every bench row gives one linear equation:

```
V_batt * d = R * I + Ke * w  (+ V0)
```

`w` is in rad/s, `Ke` in V·s/rad, `R` in ohm. For an ideal machine `Ke` is also the torque constant in N·m/A, so a single fit covers the electrical and the mechanical side. `V0` is an optional fixed ESC and wiring drop, kept only when it improves the held-out error.

Inside one propeller at one voltage, current and speed are almost proportional, so `R` and `Ke` cannot be separated from that data alone. They are identified by pooling every propeller and battery voltage recorded for the same motor and KV. Validation therefore holds out an entire propeller: fit on the others, score on the one left out. A held-out propeller is a harder test than a random row split, and the errors below are larger because of it. The fit uses Huber reweighting, so one bad bench row cannot drag the whole fit.

The vehicle side is a point mass with wheel radius, gear ratio, rolling resistance, aerodynamic drag, drivetrain efficiency, a current limit and a traction cap `mu*m*g`, integrated at 1 ms.

## Results, measured side

<p align="center">
  <img src="results/validation.png" alt="left: predicted vs measured rpm for the best motor on a held-out propeller; right: held-out speed error of all 51 scored motors" width="880">
</p>

The dataset holds 200 motors. 76 of them carry usable bench rows, and 51 of those could be fitted and validated. Every skip is counted rather than quietly dropped: 135 motors had too few usable rows (124 of them publish no bench rows at all), 5 had a single propeller, 9 had no identifiable fit. Nothing was excluded for being inconvenient.

| Motor | Kv label | R (mOhm) | Ke (V·s/rad) | fitted Kv | held-out speed error | current error |
|---|---|---|---|---|---|---|
| T-Motor IT'S 2306.5 | 1750 | 160.3 | 0.00584 | 1636 | **0.6%** | 0.48 A |
| T-Motor IT'S 2208 | 1750 | 147.9 | 0.00563 | 1696 | 0.7% | 0.32 A |
| VCI HOBBY 2207 LT - (Fire) | 2160 | 172.4 | 0.00416 | 2295 | 0.9% | 0.47 A |
| VCI HOBBY Yuki Savage 2207 | 2120 | 133.9 | 0.00414 | 2308 | 1.1% | 0.72 A |
| T-Motor F1203 | 7000 | 512.2 | 0.00167 | 5715 | 1.6% | 0.12 A |
| Axisflying AE 2207 | 1850 | 81.1 | 0.00670 | 1425 | 3.1% | 7.00 A |
| T-Motor Velox V2306 V3.0 2306 | 1500 | 300.3 | 0.00387 | 2467 | 47.6% | 9.87 A |
| BrotherHobby VS 2207 | 2400 | 129.8 | 0.00375 | 2546 | 59.4% | 40.11 A |
| BrotherHobby VY 1507 | 4150 | 300.4 | 0.00290 | 3292 | **184.9%** | 29.91 A |

Median held-out speed error 10.8%, 90th percentile 33.0%. The worst motor is useless for prediction and stays in the table anyway. All 51 rows are in [results/fit_report.md](results/fit_report.md), machine-readable in `results/fit_results.json`. That table and the headline numbers around it are checked against that file by the test suite, cell by cell, at the precision they are printed to, so a hand-edited number fails rather than ageing quietly.

<p align="center">
  <img src="results/error_landscape.png" alt="left: Kv printed on the datasheet against Kv from the bench fit, with a 40 percent band; right: held-out speed error against held-out current error" width="880">
</p>

The held-out rows are also split by whether they are interpolation or extrapolation: a row inside
the current and speed range the model was fitted on is a different test from a row outside it. Of
the 754 held-out rows, 628 sit inside that range with a pooled median error of 9.5%, and 126 sit
outside with 15.3%. So a held-out propeller is not automatically an extrapolation, and being outside
the fitted range costs about 60% more error.

That split does not explain the worst motors, and the report now carries the number that does. For
every group it prints the residual of the measured rows against the fitted plane,
`V_batt * duty - R*I - Ke*w - V0`, in millivolts. The model has three parameters, so if the rows of
one group really are one motor at one temperature, that residual should be millivolts and
structureless:

| groups | median residual |
| --- | --- |
| all 51 | 2064 mV |
| the 25 under 10% held-out error | 734 mV |
| the 8 over 30% | 3707 mV |

BrotherHobby VY 1507, the 184.9% one, scatters 5.5 V rms off its own plane with a single row 13.6 V
away. No choice of R and Ke can fit that, which is the honest reason it is unusable: the rows are
not one straight line in the voltage equation, so the fit is not a model of anything.

The report now measures where that scatter comes from. Each propeller's rows imply their own
back-EMF constant, `Ke = (V_batt*duty - R*I) / w`, and one motor measured honestly gives the same
one from every propeller. This motor's three give 0.0027, 0.0060 and 0.0083 V s/rad: a factor of
3.0, so the rows disagree about the machine they came from and no pair of parameters satisfies all
of them. That number tracks the error across the whole dataset: the rank correlation between the
per-propeller spread and the held-out error is 0.71 over the 51 groups, the 14 groups above 1.5x
have a median error of 30.6% and the 37 at or below it have 6.8%. What the dataset cannot say is
why the rows disagree (a mislabelled propeller, a hot winding, a different unit): the bench notes
are not in it. The inconsistency is measured; the reason is still the dataset's to answer.

The obvious suspect is identifiability: current and speed rise together with throttle, so a group
whose rows all come from one propeller at one voltage cannot separate resistance from back-EMF
constant at all. The report now measures that too, before any fit is attempted, and the answer is
that it is not the problem. Across the 51 scored groups the two regressors are correlated at a
median of 0.914 and the scaled design matrix has a median condition number of 5.3, which is healthy;
more to the point, the held-out error does not track either of them (rank correlation -0.37 against
the current-speed correlation, -0.18 against the condition number). A group that is *better*
conditioned is if anything more likely to be one of the bad ones.

What the error does track is how many battery voltages the group pools:

| groups | median held-out speed error |
| --- | --- |
| 8 with rows at a single voltage | 2.6% |
| 43 pooling several voltages | 15.5% |

The rank correlation between error and the voltage ratio `v_max/v_min` is 0.48, and the four worst
groups pool 4, 6, 17 and 21 distinct voltages. Pooling rows taken at different battery voltages is
where one lumped model stops being one model, which is the same thing the residuals say from the
other side. The practical reading for anyone using this tool on their own data: fit within one
battery voltage, or expect the error to be the dataset's disagreement with itself rather than your
motor's parameters.

That advice has a price, so the tool measures it rather than only recommending it. `python3 -m
drivelab fit --one-voltage` keeps, for each motor, only the battery voltage most of its rows were
measured at, and drops the rest:

| | groups scored | median held-out error | p90 | worst | rows used |
| --- | --- | --- | --- | --- | --- |
| pooled across voltages | 51 | 10.8% | 33.0% | 184.9% | all of them |
| one voltage a group | 21 | 5.4% | 32.3% | 228.4% | 2,862 dropped |

The median halves and the tail does not move, because 30 of the 51 motors no longer have enough rows
left to be fitted and scored at all. One voltage buys a cleaner model of fewer motors; pooling buys
coverage at the cost of a worse typical fit. Neither is wrong, and which one you want depends on
whether you need *this* motor or *a* motor.

Two things the figures make hard to miss:

- **The printed Kv is marketing copy, the bench row is the measurement.** The fitted Kv lands within 40% of the printed label for most motors, but 7 of 51 miss by more than that, and the median fitted-to-labelled ratio is 0.92. Fits are kept when they disagree with the label, because the label is not evidence.
- **Speed is the trustworthy output, current is indicative.** Median current error is 12.5 A. At low current the resistance term dominates, so a small absolute miss becomes a large percentage - and the three things this sentence used to say were not modelled at all are all priced now: the ESC's switching losses in `--switch-hz` and `--switch-s`, the pack's sag in `--pack-resistance`, and the hot winding in `--thermal`, with the last two off unless they are asked for. What is still outside is the fit's own accuracy on a load family that is not a propeller.

## Results, simulated side

<p align="center">
  <img src="results/gear_map.png" alt="simulated top speed, launch time and current at top speed against gear ratio" width="880">
</p>

One fitted motor, one 1.2 kg car on 11.1 V with 35 mm wheels and a 30 A limit. Gear ratio decides the outcome: peak top speed 64 km/h at gear 2.0, 37.8 km/h and 1.34 s to 10 m/s at the demo default of 6, and above roughly gear 6 the car never reaches 10 m/s at all. These are simulation outputs, and the plot says so in its own title.

### The gear question backwards

The map above runs forwards: pick a ratio, read the speed. The question someone building the car asks
is the inverse, and it does not have one answer, because top speed is not monotonic in the gear
ratio. It rises as the motor comes up to its peak power point, peaks at about 2.0 here, and falls away
once the ratio is high enough that the motor cannot spin the wheel fast enough to reach the target at
all. So the ratios that reach a target form an interval, and `drivelab gear` reports the interval
rather than a single number.

```bash
python3 -m drivelab gear --target 30 40 50
```
```
T-Motor IT'S 2306.5, 11.1 V, 1.2 kg, 30 A limit: reaching 30 km/h needs a gear ratio at most 7.77.

| | gear ratio | top speed there |
| --- | --- | --- |
| reaches the target | at most 7.77 | 30 km/h or more |
| fastest this car goes | 2.00 | 64.2 km/h |

This group clears every bar in the audit, so the answer rests on a model this package would quote.

T-Motor IT'S 2306.5, 11.1 V, 1.2 kg, 30 A limit: reaching 40 km/h needs a gear ratio between 0.81 and 5.62.

| | gear ratio | top speed there |
| --- | --- | --- |
| reaches the target | 0.81 to 5.62 | 40 km/h or more |
| fastest this car goes | 2.00 | 64.2 km/h |

This group clears every bar in the audit, so the answer rests on a model this package would quote.

T-Motor IT'S 2306.5, 11.1 V, 1.2 kg, 30 A limit: reaching 50 km/h needs a gear ratio between 1.23 and 4.18.

| | gear ratio | top speed there |
| --- | --- | --- |
| reaches the target | 1.23 to 4.18 | 50 km/h or more |
| fastest this car goes | 2.00 | 64.2 km/h |

This group clears every bar in the audit, so the answer rests on a model this package would quote.
```

The interval narrows as the target rises, which is the useful part: at 30 km/h almost any ratio works,
and by 50 km/h the car has to be geared close to its peak-power point. An end of the interval that
lands on the edge of the search grid is reported as "at most" or "at least" instead of as a number,
because the grid's edge is not the model's answer.

Each answer also carries the audit's verdict on the group it came from, because a ratio is only as
good as the motor model behind it: this group clears every bar, so the ratio is one the package would
quote. Ask for a rank that fails a bar and the same command says which one, rather than answering with
a number from a model it would not otherwise put in a README.

### The same question across motors

`gear` answers that question for one motor. The question someone shopping asks is the other way
round: of the motors this package has fitted, which reach the speed I need at the ratio I have. It has
a trap in it, because the 51 fitted groups are not equally good models - the worst misses its own
held-out propeller by 184.9% - so a motor can reach a target in the simulation and mean nothing.
`pick` answers both halves in one table and ranks by the fit, not by the predicted speed:

```bash
python3 -m drivelab pick --target 60 --gear 2.0
```

```
30 of 51 fitted groups reach 60 km/h at a 2.00 gear ratio, 11.1 V, 1.2 kg, 30 A: 2 of those clear
every bar in the audit. Ranked by the fit, not by the predicted speed.

| motor | top speed there | held-out error | audit |
| --- | --- | --- | --- |
| T-Motor IT'S 2306.5 | 64.2 km/h | 0.6% | ok |
| T-Motor IT'S 2208 | 63.0 km/h | 0.7% | ok |
| CNHL SpeedyPizza AxisFlying Diavola 2207 | 68.9 km/h | 1.6% | fails residual, Ke, R |
| VCI HOBBY Spark 2208 | 62.4 km/h | 1.8% | fails residual, voltage, R |
| VCI HOBBY VCI Spark 2207 Pro | 66.7 km/h | 2.2% | fails residual, R |
| Axisflying AF2207.5 | 69.2 km/h | 2.3% | fails residual, R |
| T-Motor F60 2207.5 Pro V-LV | 69.8 km/h | 2.7% | fails residual |
| Axisflying AE V2 2306.5 | 69.6 km/h | 3.0% | fails residual, Ke, R |
```

At 60 km/h the motor choice starts to matter: 30 of the 51 groups get there at a 2.00 ratio, and two
of those clear every bar in the audit. That is the honest answer to "which motor gets me to 60" -
two, and they are the two the top of the table already had. At 40 km/h it is 48 of 51 reaching it,
which says the speed is not what separates these motors at all: what separates them is how much of
the answer to believe, and the last column is where that judgement sits.

The audit column is not a second opinion. The demo page already carries the audit's verdict for every
motor, and this table used to carry a 30% held-out bar instead, so the command and the page disagreed
about which motors were usable. They use the same bars now, which is why the count fell from 29 to 2:
a fit inside 30% on its held-out propeller can still fail on its plane residual or on a resistance the
fit pins to worse than 25%.

What the table cannot say is that a car with any of these motors reaches the speed. Every number in
it is one group's own fitted model run through the same car - 11.1 V, 1.2 kg, a 30 A limit, 0.035 m
wheels - so the rows differ only in the motor model and never in the bench it came from. The audit
bars are this repository's own choices and not a standard, the target and the ratio are one point
rather than a range, and a group whose fit is good on one propeller can still be wrong on the
propeller a real car uses. It also inherits every assumption in the simulation section:
no rotor inertia, no pack sag, no thermal derating, all of which cost speed in a real car.

### How many digits of that are real

The car numbers inherit whatever the fit does not know. The fit is linear in `(R, Ke, V0)`, so its
standard errors come out of the least-squares covariance directly, and `python3 -m drivelab
sensitivity` pushes them through the same simulation: `Ke` and `R` are moved by one and two standard
errors in a grid, and the envelope of the outputs is what gets reported.

| motor | `Ke` known to | `R` known to | top speed | across ±2σ | spread |
| --- | --- | --- | --- | --- | --- |
| T-Motor IT'S 2306.5 (best fit) | 1.1% | 3.0% | 37.8 km/h | 37.0 to 38.7 | 4.4% |
| T-Motor VELOX V2 2207 | 5.0% | 42.0% | 39.6 km/h | 35.7 to 44.8 | 23.1% |
| median of the 51 groups | 9.0% | 32.8% | - | - | - |

For the best-fitting motor the top speed is worth quoting to about half a km/h. For a typical motor
in this dataset it is worth quoting to about ten, and the launch time moves with it. That is the
honest resolution of the simulated side, and it is a consequence of the fit rather than of the
vehicle model: the same car model given a well-determined motor reproduces to 4%.

The envelope uses only grid points with positive, finite `Ke` and `R`. A poorly constrained fit can
produce nonphysical trial values: for example, rank 38 excludes 10 of the 25 grid points rather than
mistaking a negative resistance for a motor that cannot accelerate. The command reports the number
of physical points that reach the requested target. The time range includes only those points.

```bash
python3 -m drivelab sensitivity --rank 38 --target 7
```

This is a sensitivity grid using marginal standard errors, not a confidence interval. It does not
account for correlations between fitted parameters, or for model error on a real vehicle.

### What a pack that sags under load costs

Every number above holds the bus at its open-circuit voltage, which is what a bench supply does and
what no battery does. The pack, its connector and the wiring drop `i * R_pack`, so the voltage the
winding sees is `battery_v - i * R_pack` and the current that flows is `(battery_v - Ke*w) / (R + R_pack)`.
`--pack-resistance` adds that, in milliohms, and it is **assumed** rather than measured: it is off by
default, so every number elsewhere in this repository is unchanged.

```bash
python3 -m drivelab sim --fit results/fit_results.json --battery 11.1 --gear 6 --wheel 0.035 \
        --mass 1.2 --current 30 --target 10 --pack-resistance 20
```

| pack resistance | top speed | against no pack | time to the target | against no pack |
| ---: | ---: | ---: | ---: | ---: |
| 0 mOhm | 37.83 km/h | +0.0% | 1.342 s | +0.0% |
| 20 mOhm | 37.59 km/h | -0.6% | 1.384 s | +3.1% |
| 40 mOhm | 37.36 km/h | -1.2% | 1.439 s | +7.2% |
| 100 mOhm | 36.70 km/h | -3.0% | 1.710 s | +27.4% |
| 200 mOhm | 35.69 km/h | -5.7% | never reaches it | - |

The table is the code's now (`vehicle.pack_sag_rows`), where it used to be three rows typed by hand,
and the sweep goes further than a small pack: at 100 mOhm the launch pays 27% and the top speed 3%,
and at 200 mOhm the car never reaches 10 m/s inside the run at all, which is a result and not a
missing number.

The launch pays for it and the top speed barely notices, because the current is 30 A at the start
and 3.6 A at the end: the same resistance is a 0.6 V drop at one and 0.07 V at the other. That is
the shape of the effect, not a claim about a particular pack. Forty milliohms is roughly what a
small 3S pack plus its connector and wiring looks like, and it is a guess this repository cannot
check.

### Holding still on the hill

Every number above is a car that is moving. The question a drivetrain buyer asks first is the
opposite one: can it hold the car on my hill, and for how long before the winding gives up. That is a
steady state, so it is arithmetic rather than integration - the wheels supply the along-slope weight
plus rolling resistance, and the current is that torque over `Ke` - and `hold` puts it against both
limits that matter, the drive's current limit and the winding's continuous rating:

```bash
python3 -m drivelab hold --mass 6 --grades 0 10 20 30 40
```

```
| grade | force to hold | current | of the limit | volts | continuous rating | time to the limit |
| --- | --- | --- | --- | --- | --- | --- |
| 0% | 1.2 N | 1.31 A | 4% | 0.21 V | 14.69 A | forever |
| 10% | 7.0 N | 7.80 A | 26% | 1.25 V | 14.69 A | forever |
| 20% | 12.7 N | 14.10 A | 47% | 2.26 V | 14.69 A | forever |
| 30% | 18.0 N | 20.03 A | 67% | 3.21 V | 14.69 A | 21 s |
| 40% | 23.0 N | 25.48 A | 85% | 4.09 V | 14.69 A | 10 s |

Holding still is a steady state, so this is arithmetic rather than a simulation: the wheels supply the along-slope weight plus rolling resistance, and the current is that torque over Ke. On the flat it takes 1.31 A; at 40% it takes 25.48 A, 85% of the 30 A limit, against a continuous rating of 14.69 A. That is above the rating, so it holds the hill for 10 s before the winding reaches its limit and then has to let go: a drive sized to hold the car still is sized by the continuous rating, not by the current limit.
```

```
| Rth (K/W) | Cth 4 J/K | Cth 8 J/K | Cth 16 J/K |
| ---: | ---: | ---: | ---: |
| 1 | forever | forever | forever |
| 2 | 11 s | 21 s | 43 s |
| 4 | 7 s | 15 s | 29 s |
```

That 21 s is one cell of a nine-cell table, and the two numbers that fill it are the winding's
thermal path - 2 K/W to ambient and 8 J/K of capacity - neither of which is measured here. Doubling
the capacity doubles the time, because the hold time is `Rth Cth ln(1 - dT_lim / rise)` and the
capacity enters it linearly; halving the resistance to 1 K/W takes the winding below its limit
altogether and the answer becomes "forever", because the rise is `P Rth` and at 1 K/W it never
reaches 120 C. So the honest reading of the table above is that the drive holds 30% for somewhere
between seven seconds and ever, depending on a thermal path nobody here has measured.

The 1.2 kg car holds a 40% grade on 5.10 A and never thinks about it. The 6 kg car is the case worth
reading: it holds 20% indefinitely at 14.10 A, and 30% only for 21 seconds, because 20.03 A is above
the winding's 14.69 A rating even though it is well inside the 30 A current limit. A drivetrain sized
to stand still on a hill is sized by the continuous rating, which is a number the acceleration and top
speed sections never use.

### The third number the fit returns, which the car does not use

The fit solves `V_batt * duty = R I + Ke w + V0` for three numbers per motor. The vehicle simulation
takes the first two and leaves V0 out. That is a choice, not an oversight, and `v0` prices it: the
demo car with each motor's own V0 against the same car with V0 at zero.

```bash
python3 -m drivelab v0 --fit results/fit_results.json
```

```
The fit returns three numbers per motor - R, Ke and a fixed voltage offset V0 - and the
vehicle simulation has only ever used the first two. This is what using the third would
cost: the demo car, once with V0 at zero and once with each motor's own fitted value.

| motor | V0 | top, V0 at 0 | top, with V0 | change | 0-10, V0 at 0 | with V0 |
| --- | --- | --- | --- | --- | --- | --- |
| CNHL SpeedyPizza AxisFlying Diavola 2207 | -8.58 V | 25.66 | 45.34 | +76.7% | never | 1.28 s |
| Flash Hobby Arthur 2807 | -5.90 V | 23.44 | 35.65 | +52.1% | never | never |
| T-Motor Pacer V3.2 2207 | -5.77 V | 29.79 | 45.04 | +51.2% | never | 1.28 s |
| Axisflying AF2207.5 | -5.69 V | 29.63 | 44.54 | +50.3% | never | 1.28 s |
| BrotherHobby Avenger 2808 | +4.96 V | 56.75 | 35.34 | -37.7% | 1.28 s | never |
| T-Motor F60 2207.5 Pro V-LV | -4.22 V | 32.50 | 44.55 | +37.1% | never | 1.28 s |

Of the 51 motors, 20 move the top speed by more than 1% and the median move is 0.00%. The
sign of the extreme rows is the interesting part: a negative V0 says the pack delivers more
than its terminal voltage, which no wiring does. It is the fit absorbing something else -
the throttle-to-duty mapping, most likely - so it is not a drop to subtract, and the
simulation keeps V0 at zero on purpose. What the table says is which motors that choice
matters for, and it is not all of them.
```

What that means for a shortlist: if the motor you picked is in the tail of that table, its top speed
is being quoted from a fit that could not separate V0 from Ke, and the number to trust there is the
held-out fit error beside it, not the speed. For the other thirty-one it makes no difference at all,
which is why the car keeps the offset out rather than carrying a parameter that is unphysical in some
rows.

### The hill the pack cannot hold, as opposed to the one the winding cannot

The holding numbers above are thermal: how long before the winding gives up. There is a second way to
fail, and it has nothing to do with time. At zero speed there is no back-EMF, so the whole pack
voltage drops across the winding and the pack's own resistance, and the current the hill needs has to
fit under the rail. `hold-sag` puts pack resistance in and finds where it stops fitting:

```bash
python3 -m drivelab hold-sag --fit results/fit_results.json --grade 30 --mass 6
```

```
| pack resistance | current to hold | volts it needs | of the rail | holds |
| --- | --- | --- | --- | --- |
| 0 mOhm | 20.03 A | 3.21 V | 50% | yes |
| 20 mOhm | 20.03 A | 3.61 V | 56% | yes |
| 50 mOhm | 20.03 A | 4.21 V | 66% | yes |
| 100 mOhm | 20.03 A | 5.21 V | 81% | yes |
| 160 mOhm | 20.03 A | 6.42 V | 100% | no |
| 200 mOhm | 20.03 A | 7.22 V | 113% | no |

On a 30% grade with a 6.0 kg car the drive needs 20.03 A to hold. With no pack resistance
that is 3.21 V of the 6.41 V rail; at 160 mOhm it is 6.42 V and the drive cannot push it at
all, however long the winding lasts. So the pack sets a limit on the hill, not a limit on
time, and it is a different failure from the thermal one.
```

The 6 kg car's 30% hold needs 20.03 A whatever the pack does, so the volts are linear in the pack
resistance: 3.21 V of the 6.41 V rail on a perfect pack, and past the rail at about 160 mOhm. That is
ten times a realistic pack, which is why the thermal limit is the one that binds - but it is a
different limit, and a heavier car or a lower battery moves the crossover down rather than away.

## The brake, which is a force and not a thermal budget

The hold section is arithmetic on a winding: the current a grade takes and how long the copper lasts
at it, ending with the note that a real drive would use the brake instead and that the brake is not
modelled. A brake is the simpler of the two - static, no current, no winding temperature, no time
limit - and the only question it has is whether the clamp force is there. The force the wheels have
to resist is the slope less whatever rolling resistance already holds, at the wheel it is a torque
`F r_wheel`, and at the disc it is `T / (mu r_disc)` of clamp force. The pad's coefficient is the one
number nobody here has measured, so it is swept.

```bash
python3 -m drivelab brake
```
```
<!-- brake:start -->
| grade | the force the drive resists | what the brake resists | of which the slope | the wheel torque | pad coefficient | the clamp force | against the car's weight |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0% | 1.2 N | 0.0 N | 0.0 N | 0.00 N m | 0.25 | 0 N | 0.00x |
| 0% | 1.2 N | 0.0 N | 0.0 N | 0.00 N m | 0.35 | 0 N | 0.00x |
| 0% | 1.2 N | 0.0 N | 0.0 N | 0.00 N m | 0.45 | 0 N | 0.00x |
| 10% | 7.0 N | 4.7 N | 5.9 N | 0.16 N m | 0.25 | 33 N | 0.56x |
| 10% | 7.0 N | 4.7 N | 5.9 N | 0.16 N m | 0.35 | 23 N | 0.40x |
| 10% | 7.0 N | 4.7 N | 5.9 N | 0.16 N m | 0.45 | 18 N | 0.31x |
| 20% | 12.7 N | 10.4 N | 11.5 N | 0.36 N m | 0.25 | 73 N | 1.24x |
| 20% | 12.7 N | 10.4 N | 11.5 N | 0.36 N m | 0.35 | 52 N | 0.88x |
| 20% | 12.7 N | 10.4 N | 11.5 N | 0.36 N m | 0.45 | 40 N | 0.69x |
| 30% | 18.0 N | 15.8 N | 16.9 N | 0.55 N m | 0.25 | 111 N | 1.88x |
| 30% | 18.0 N | 15.8 N | 16.9 N | 0.55 N m | 0.35 | 79 N | 1.34x |
| 30% | 18.0 N | 15.8 N | 16.9 N | 0.55 N m | 0.45 | 61 N | 1.04x |
| 40% | 23.0 N | 20.8 N | 21.9 N | 0.73 N m | 0.25 | 145 N | 2.47x |
| 40% | 23.0 N | 20.8 N | 21.9 N | 0.73 N m | 0.35 | 104 N | 1.76x |
| 40% | 23.0 N | 20.8 N | 21.9 N | 0.73 N m | 0.45 | 81 N | 1.37x |

The flat rows are the control, and they are zero: on level ground the slope term vanishes
and rolling resistance is on the car's side, so the brake's requirement is nothing while the
drive's is 1.2 N of rolling resistance it does not have to supply either. That is the check
that the two forces in the table are not the same force. On the steepest grade the brake
resists 21 N of the 23 N the drive does, and the clamp force is 145 N with the softest pad
and 81 N with the stiffest - a factor of 1.8 between two pads a buyer would not think of as
different. And it is static: no current, no winding temperature, and no time limit, which is
the whole difference from the table above - the brake's job is a force and the motor's is a
thermal budget.

What is still assumed: the pad coefficient is swept rather than measured, and the disc's own
radius is this car's wheel rather than a part. Fade and which axle the brake is on are in
the section below, which prices both. The release time is no longer one of them either: it
is priced further down (`python3 -m drivelab brake-release`), and it is a lag that costs a
launch when the drive can hold the grade and buys roll-back when it cannot. What it closes
is the Limits line - the brake that would hold the car instead of the winding is a clamp
force now, and it is the one number a brake is chosen by.
<!-- brake:end -->
```

## Which axle, and what fade costs

The brake section ends by naming the two things it does not have: which axle the brake is on, and
fade. Both are one number away from the clamp force it does compute.

The axle is a question of grip, not of clamp. Standing on a slope, the weight's line through the
centre of gravity moves load forward by ``m g sin(theta) h / L`` and takes the same amount off the
rear, so each axle's normal load is a different number on a grade than it is on the flat. A brake bias
splits the force front and rear, and each axle can only pass what its own load and the tyre's friction
allow - so the car holds the grade while both are under their own limit, and the axle that reaches its
limit first is the one that decides.

<!-- brake_axle:start -->
| grade | bias to the front | front axle load | rear axle load | front at its limit | rear at its limit | first to slip | holds |
| ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| 0% | 0.50 | 29.4 N | 29.4 N | 0.00 | 0.00 | front | yes |
| 0% | 0.60 | 29.4 N | 29.4 N | 0.00 | 0.00 | front | yes |
| 0% | 0.70 | 29.4 N | 29.4 N | 0.00 | 0.00 | front | yes |
| 0% | 0.80 | 29.4 N | 29.4 N | 0.00 | 0.00 | front | yes |
| 10% | 0.50 | 31.0 N | 27.5 N | 0.08 | 0.09 | rear | yes |
| 10% | 0.60 | 31.0 N | 27.5 N | 0.09 | 0.07 | front | yes |
| 10% | 0.70 | 31.0 N | 27.5 N | 0.11 | 0.05 | front | yes |
| 10% | 0.80 | 31.0 N | 27.5 N | 0.12 | 0.03 | front | yes |
| 20% | 0.50 | 32.3 N | 25.4 N | 0.16 | 0.20 | rear | yes |
| 20% | 0.60 | 32.3 N | 25.4 N | 0.19 | 0.16 | front | yes |
| 20% | 0.70 | 32.3 N | 25.4 N | 0.23 | 0.12 | front | yes |
| 20% | 0.80 | 32.3 N | 25.4 N | 0.26 | 0.08 | front | yes |
| 30% | 0.50 | 33.3 N | 23.1 N | 0.24 | 0.34 | rear | yes |
| 30% | 0.60 | 33.3 N | 23.1 N | 0.28 | 0.27 | front | yes |
| 30% | 0.70 | 33.3 N | 23.1 N | 0.33 | 0.20 | front | yes |
| 30% | 0.80 | 33.3 N | 23.1 N | 0.38 | 0.14 | front | yes |
| 40% | 0.50 | 33.9 N | 20.8 N | 0.31 | 0.50 | rear | yes |
| 40% | 0.60 | 33.9 N | 20.8 N | 0.37 | 0.40 | rear | yes |
| 40% | 0.70 | 33.9 N | 20.8 N | 0.43 | 0.30 | front | yes |
| 40% | 0.80 | 33.9 N | 20.8 N | 0.49 | 0.20 | front | yes |
<!-- brake_axle:end -->

Two controls sit in that table. On the flat every utilisation is zero, because rolling resistance
already holds the car and the brake's job is nothing - the same control the brake table has. And the
ideal bias - the split that puts both axles at the same utilisation - comes out at 0.50 on the flat,
which is the static load split, and rises by 0.03 for every ten points of grade: 0.53 at 10%, 0.59 at
30%, 0.62 at 40%. A bias chosen on the flat is therefore rear-heavy on every hill, and the steeper
the hill the more rear-heavy it is.

The number that matters is not the clamp. With this car's geometry and a 0.6 bias the steepest grade
it can hold is 72.6% on dry rubber, and the same car on a wet road at a tyre coefficient of 0.3 holds
31.8% - the tyre gives up long before the brake does. That is why the brake table's 40% row is not a
statement that the car can hold 40%: it is a statement about clamp force, and on a wet road the
question is already answered no.

<!-- brake_fade:start -->
| pad temperature | cold coefficient | coefficient there | clamp force for the same hold | against the cold clamp |
| ---: | ---: | ---: | ---: | ---: |
| 20 C | 0.25 | 0.250 | 145 N | 1.00x |
| 20 C | 0.35 | 0.350 | 104 N | 1.00x |
| 20 C | 0.45 | 0.450 | 81 N | 1.00x |
| 150 C | 0.25 | 0.207 | 175 N | 1.21x |
| 150 C | 0.35 | 0.290 | 125 N | 1.21x |
| 150 C | 0.45 | 0.373 | 97 N | 1.21x |
| 250 C | 0.25 | 0.174 | 208 N | 1.43x |
| 250 C | 0.35 | 0.244 | 149 N | 1.43x |
| 250 C | 0.45 | 0.314 | 116 N | 1.43x |
| 400 C | 0.25 | 0.125 | 291 N | 2.00x |
| 400 C | 0.35 | 0.175 | 208 N | 2.00x |
| 400 C | 0.45 | 0.225 | 162 N | 2.00x |
| 600 C | 0.25 | 0.075 | 485 N | 3.33x |
| 600 C | 0.35 | 0.105 | 346 N | 3.33x |
| 600 C | 0.45 | 0.135 | 269 N | 3.33x |
<!-- brake_fade:end -->

Fade is the same arithmetic with the pad's coefficient falling instead of the load moving. The clamp
force a hold needs is ``T_wheel / (mu r_disc)``, so a pad that has lost half its coefficient needs
twice the clamp for the same grade: at 400 C a brake that holds 40% at 81 N cold needs 162 N, and at
600 C it needs 269 N. A brake sized on the cold coefficient and a dry pad is sized for a third of the
force it will be asked for at the bottom of a long descent.

The fade curve is supplied, not measured - a linear drop to half the cold coefficient by 400 C with a
floor at 0.30 of it, which is what stops the last row at 3.33x rather than letting it run away. No pad
here is a part, and the floor is the assumption the last row rests on.

What the table could not answer is the temperature it is asked at. That needs no thermal model to be
answered at all: a descent does `m g H (sin(theta) - crr cos(theta))` of work on the brakes, a share of
it goes into the disc, and the disc's own capacity turns that into kelvin. The two numbers nobody here
measured - the capacity and the share - are supplied, and the share is an upper bound in the direction
that matters, because a disc that cools as it heats is cooler than this.

```bash
python3 -m drivelab brake-descent
```
```
| drop on a 40% grade | work on the brakes | what the disc takes | its rise | it ends at |
| ---: | ---: | ---: | ---: | ---: |
| 10 m | 208 J | 104 J | 0.6 K | 20.6 C |
| 50 m | 1038 J | 519 J | 3.0 K | 23.0 C |
| 200 m | 4153 J | 2077 J | 11.9 K | 31.9 C |
| 1000 m | 20767 J | 10384 J | 59.3 K | 79.3 C |

A 10 m descent on a 40% grade is 0.6 K of disc, and a kilometre is 59 K, so the disc ends at
79 C - below the temperature at which the curve in the table above has lost even a tenth of
its coefficient, and a kilometre is as far as this table goes. So the fade rows are what a
vehicle with more mass per disc reaches and this one does not: on a 6 kg car with a 0.35 kg
disc the cold coefficient is the right one to size the brake by, and the fade table is the
answer to a question this car asks and cannot get wrong. The capacity and the share are
supplied, and the share is an upper bound in the direction that matters: a disc that cools
as it heats is cooler than this.
```

So the fade rows above are what a vehicle with more mass per disc reaches, and this one does not: a
kilometre of 40% descent ends the disc at 79 C, which is below the temperature at which the curve has
lost a tenth of its coefficient. The cold coefficient is the right one to size this brake by, and the
fade table is the answer to a question this car asks and cannot get wrong.

## What the brake's release time costs, which the brake table leaves outside it

The brake table is a clamp force and it ends by naming what it leaves out: fade, the disc's thermal
capacity, the release time, and which axle the brake is on. The release time is the one of those that
needs no new material property. The clamp does not let go in an instant - it holds for a dead time and
then falls with a time constant, `F_b(t) = F_b0 exp(-(t - t_d) / tau)` - and everything the drive
pushes while it is still biting goes into the pad. The car is the point mass this repository already
has, with the drive's current from the same voltage equation, the traction cap from the launch
section, rolling resistance, drag and the grade. No brake here is a part, so the release time is
swept rather than chosen, and so is the drive's current - as a multiple of the current the grade
itself needs, because that is what decides which of three answers the row is.

```bash
python3 -m drivelab brake-release
```
```
| the drive, x the hold current | the release time constant | the clamp force it starts with | the car moves at | what the pad absorbs | where the car is at 1 s | its fastest |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.6x | 0.00 s | 15.8 N | 0.032 s | 0.00 J | -0.397 m | 1.629 m/s |
| 0.6x | 0.02 s | 15.8 N | 0.070 s | 0.00 J | -0.363 m | 1.594 m/s |
| 0.6x | 0.10 s | 15.8 N | 0.189 s | 0.02 J | -0.246 m | 1.453 m/s |
| 0.6x | 0.30 s | 15.8 N | 0.457 s | 0.18 J | -0.074 m | 1.101 m/s |
| 1.0x | 0.00 s | 15.8 N | never | 0.00 J | +0.000 m | 0.000 m/s |
| 1.0x | 0.02 s | 15.8 N | never | 0.00 J | +0.000 m | 0.000 m/s |
| 1.0x | 0.10 s | 15.8 N | never | 0.00 J | +0.000 m | 0.000 m/s |
| 1.0x | 0.30 s | 15.8 N | never | 0.00 J | +0.000 m | 0.000 m/s |
| 1.5x | 0.00 s | 15.8 N | 0.027 s | 0.00 J | +0.721 m | 2.943 m/s |
| 1.5x | 0.02 s | 15.8 N | 0.050 s | 0.00 J | +0.676 m | 2.902 m/s |
| 1.5x | 0.10 s | 15.8 N | 0.115 s | 0.07 J | +0.518 m | 2.721 m/s |
| 1.5x | 0.30 s | 15.8 N | 0.253 s | 0.59 J | +0.256 m | 2.262 m/s |

The zero-time-constant rows are the control. The clamp still holds for the dead time and
then is gone, so at 1.5x the pad absorbs 0.00 J - a brake that has let go does no work - and
the car leaves at 0.027 s. At the slowest release the same car is at +0.256 m after 1 s
against +0.721 m, so 0.47 m of launch is what the release costs, and the pad takes 0.59 J
doing it. The other side of the same lag is the rows at the top: at 0.6x the drive cannot
hold the grade, the car rolls back -0.397 m in the first second with the brake already gone,
and -0.074 m with it still fading - so a slow release buys back 0.32 m of roll-back, which
is the same lag doing the opposite job. The 1.0x row is the third answer: the drive holds
the grade itself, nothing moves at any release time, and the brake is not part of the
question.

What the joules are worth: the pad absorbs the clamp force times the distance the car moves
while it is still biting, so the number goes with the car's weight and with the grade, and
this is a 6.0 kg car. Fade is in now, as a clamp force against a supplied curve and a
descent that gives the temperature (`brake-fade`, `brake-descent`, the section above) - and
on this car a kilometre of 40% descent reaches 79 C, which is not enough to fade anything.
```

## What happens after the winding gives up, which the hold table stops short of

The hold table ends at the winding's limit and says the drive "has to let go". What follows is not a
controller and not a brake, because this repository has neither: with no torque the car is a mass on a
slope with rolling resistance and drag, `m dv/dt = m g sin(theta) - crr m g cos(theta) - rho cd A v^2 / 2`,
and the answer is a roll-back. `vehicle.rollback_rows` integrates that. The two rows that matter are
the controls: on the flat, and on a grade shallow enough that rolling resistance beats the slope
(`tan(theta) < crr`, which is 2% at this coefficient), the car does not move at all.

```bash
python3 -m drivelab rollback
```
```
| grade | acceleration at rest | does it move | to 1 m/s | to 3 m/s | distance in the first second |
| ---: | ---: | --- | ---: | ---: | ---: |
| 0% | -0.196 m/s2 | no | - | - | 0.00 m |
| 1% | -0.098 m/s2 | no | - | - | 0.00 m |
| 2% | +0.000 m/s2 | no | - | - | 0.00 m |
| 5% | +0.294 m/s2 | yes | 3.42 s | 10.73 s | 0.15 m |
| 15% | +1.261 m/s2 | yes | 0.79 s | 2.41 s | 0.63 m |
| 30% | +2.631 m/s2 | yes | 0.38 s | 1.15 s | 1.31 m |

the steepest grade that still does not move: 2%, and the shallowest that does is 5%, where the slope beats rolling resistance by 0.2939 m/s2 - the balance point is tan(theta) = crr, which is 2% at this coefficient
```

The 30% row is the one that pairs with the hold table's 21 s: the car reaches 1 m/s in 0.38 s and has
moved 1.31 m in the first second, so the time the winding bought is worth nothing after it expires
unless something else is holding the car. The balance point is where the two kinds of row meet, at
2% - that is `tan(theta) = crr`, arithmetic about the coefficient rather than about the drive, and the
one grade in this table whose answer depends on no motor at all.

What this does not model: the brake that would hold the car instead, and a controller that would
release the hold on purpose rather than when the winding forces it.

### What the drive's own losses cost

Every number in this section runs the motor straight off the pack, which is a controller that loses
nothing. A real ESC conducts the motor current through its bridge and switches the bus voltage, and
the two together are what a datasheet calls its efficiency. With the same current in as out, a
constant efficiency is exactly a bus voltage scaled by it, so it is a tax on the bus - and the bus is
what limits a car at the top of its speed range, not at the start, where the tyre is. `esc-loss` runs
the demo car at several efficiencies against the lossless case:

```bash
python3 -m drivelab esc-loss --fit results/fit_results.json
```

```
| drive efficiency | top speed | against lossless | 0-10 m/s | against lossless |
| --- | --- | --- | --- | --- |
| 100% | 37.83 km/h | +0.0% | 1.342 s | +0.0% |
| 98% | 37.10 km/h | -1.9% | 1.410 s | +5.1% |
| 95% | 36.01 km/h | -4.8% | 2.201 s | +64.0% |
| 90% | 34.19 km/h | -9.6% | never reaches it | - |
| 85% | 32.36 km/h | -14.5% | never reaches it | - |

The lossless run reaches 37.83 km/h and 1.34 s to 10 m/s. At 95% the top speed loses 4.8%
and the launch costs 64.0% more time - the two are not the same number because they are not
the same limit. The start of a launch is the tyre's, so the bus has nothing to do with it;
the end of one is the bus's, because the target sits at 95% of this car's top speed. At 85%
the car cannot reach the target at all: the top speed is 32.36 km/h, 1.01 m/s short.
```

The two columns move differently for a reason that is worth having in numbers. At 95% the top speed
loses 4.8%, which is roughly the efficiency itself, because the top speed is where the bus is the only
limit left. The 0-10 m/s time costs 64%, and that is not a typo: the target is 95% of this car's
lossless top speed, so the last stretch of the launch is entirely voltage-limited and a 5% bus cut
pushes the top speed to within 1.8 km/h of the target. At 90% the car never reaches 10 m/s at all.
A number like "the ESC is 95% efficient" reads as a small correction and is a large one for any car
whose target is close to its top speed.

This is one number standing in for a frequency- and current-dependent loss, and it is not the same
quantity as `drivetrain_eff`, which is mechanical: motor shaft to road. Both default to their lossless
values, so every other number in this README is unchanged.

That paragraph used to be a caveat. It is now a measurement, because the two ways to charge for the
drive are not the same tax and `esc-loss --esc-rdson` runs both on the same car:

```bash
python3 -m drivelab esc-loss --esc-rdson 0.002 0.004 0.008
```

```
| drive model | top speed | against lossless | 0-10 m/s | against lossless |
| --- | --- | --- | --- | --- |
| 100% efficiency | 37.83 km/h | +0.0% | 1.342 s | +0.0% |
| 98% efficiency | 37.10 km/h | -1.9% | 1.410 s | +5.1% |
| 95% efficiency | 36.01 km/h | -4.8% | 2.201 s | +64.0% |
| 90% efficiency | 34.19 km/h | -9.6% | never reaches it | - |
| 85% efficiency | 32.36 km/h | -14.5% | never reaches it | - |
| 2 mOhm series | 37.81 km/h | -0.1% | 1.346 s | +0.3% |
| 4 mOhm series | 37.78 km/h | -0.1% | 1.350 s | +0.6% |
| 8 mOhm series | 37.73 km/h | -0.2% | 1.358 s | +1.2% |
```

The constant-efficiency model is an order of magnitude harsher than the physics at this car's
currents. A 95% efficiency costs 4.8% of top speed and 64% of the 0-10 m/s time; an 8 mOhm bridge -
two 4 mOhm devices in the path, which is a plausible 30 A part - costs 0.2% and 1.2%. The efficiency
number is not wrong as a description of a whole drive at its worst operating point, but using it as a
single multiplier puts the loss where it does not belong: a series resistance costs I^2 R, so it bites
at the launch where the current is, and the efficiency multiplier bites at the top of the speed range
where the bus is the limit. On a car whose target is close to its top speed the second is the larger
error, and the table says by how much.

What the table cannot say is which model is right for a particular ESC. Neither has a switching term: the resistance charges conduction only, and a real bridge also loses switching energy every edge, at a
rate that rises with frequency and with bus voltage. That was a bracket in the last paragraph of this
section for one cycle. It is now the third row kind, because the term turns out to be the easy one:
every edge burns `V_bus * I * t`, three legs switch once per PWM period, so the power is
`3 * f * t * V_bus * I` - proportional to the bus voltage and to the current in exactly the way a
constant efficiency is, and to nothing else. A switching term is therefore not a new kind of loss in
this model, it is an efficiency with a reason attached, and the frequency and edge time are what give
it a number:

```bash
python3 -m drivelab esc-loss --esc-rdson 0.008 --switch-hz 10000 20000 40000 --switch-s 60e-9
```

```
| drive model | top speed | against lossless | 0-10 m/s | against lossless |
| --- | --- | --- | --- | --- |
| 100% efficiency | 37.83 km/h | +0.0% | 1.342 s | +0.0% |
| 98% efficiency | 37.10 km/h | -1.9% | 1.410 s | +5.1% |
| 95% efficiency | 36.01 km/h | -4.8% | 2.201 s | +64.0% |
| 90% efficiency | 34.19 km/h | -9.6% | never reaches it | - |
| 85% efficiency | 32.36 km/h | -14.5% | never reaches it | - |
| 8 mOhm series | 37.73 km/h | -0.2% | 1.358 s | +1.2% |
| 10 kHz @ 60 ns (99.82%) | 37.76 km/h | -0.2% | 1.347 s | +0.4% |
| 20 kHz @ 60 ns (99.64%) | 37.70 km/h | -0.3% | 1.351 s | +0.7% |
| 40 kHz @ 60 ns (99.28%) | 37.57 km/h | -0.7% | 1.361 s | +1.4% |
```

At 20 kHz with 60 ns edges the bridge is worth 99.64%, which costs the car 0.34% of its top speed and
0.7% of its launch time - the same order as the 8 mOhm series row, which is the point: the bracket
closes near the series rows and nowhere near the efficiency rows. And the two terms are not the same
term with a different constant. At the top-speed current of 3.6 A the bridge loses 0.15 W to switching
and 0.11 W to conduction, so switching is the larger of the two where the bus is the limit; at the
30 A launch limit it is 1.2 W against 7.2 W, so conduction is the larger one where the current is. A
drive with both - 8 mOhm and 20 kHz at 60 ns - costs 0.59% of top speed and 1.9% of the launch time,
against the 4.8% and 64% the 95% row charges for the same car. Frequency is what decides which of the
two wins as a drive is pushed, which is why the table sweeps it: at 40 kHz the switching term is worth
0.7% of top speed on its own, twice the 20 kHz row, and it keeps growing while the conduction row does
not move at all.

What the switching rows cannot say: the loss is assumed proportional to current, which is a
hard-switched bridge with no output capacitance and no reverse recovery, so a real drive at light load
loses more than this says; the constant is three legs at one edge time each, and a bridge whose two
devices per leg both switch hard can be up to twice it; 60 ns is assumed, not read from a datasheet,
and a slow gate drive would double it; and the frequency is the drive's own, not a choice this model
makes. The dead interval is priced separately below, and it is a fraction of the device drop rather
than a rival to it; the device drop itself is assumed constant, and at 3.6 A the drop of a real
device is not obviously small against the 0.11 W of conduction there.


### The third loss, which is a constant

Conduction and switching are both proportional to something: I^2 R to the current squared, the
switching term to the bus voltage times the current. A bridge's third loss is proportional to the
current alone, because one device carries the whole current at every instant and it costs a fixed
voltage to push it through: `--esc-drop` puts that voltage in series and prices it on the same car.

```bash
python3 -m drivelab esc-loss --esc-rdson 0.008 --switch-hz 20000 --switch-s 60e-9 --esc-drop 0.7 1.4
```

```
| drive model | top speed | against lossless | 0-10 m/s | against lossless |
| --- | --- | --- | --- | --- |
| 100% efficiency | 37.83 km/h | +0.0% | 1.342 s | +0.0% |
| 98% efficiency | 37.10 km/h | -1.9% | 1.410 s | +5.1% |
| 95% efficiency | 36.01 km/h | -4.8% | 2.201 s | +64.0% |
| 90% efficiency | 34.19 km/h | -9.6% | never reaches it | - |
| 85% efficiency | 32.36 km/h | -14.5% | never reaches it | - |
| 8 mOhm series | 37.73 km/h | -0.2% | 1.358 s | +1.2% |
| 0.7 V device drop | 35.54 km/h | -6.1% | never reaches it | - |
| 1.4 V device drop | 33.24 km/h | -12.1% | never reaches it | - |
| 20 kHz @ 60 ns (99.64%) | 37.70 km/h | -0.3% | 1.351 s | +0.7% |
```

A 0.7 V drop costs 6.1% of the top speed and the car does not reach 10 m/s at all, against 0.2% for
the 8 mOhm series resistance and 0.3% for the switching term. The reason is in the numbers already in
the table: at the top of the speed range this car's drive carries 3.6 A, where I^2 R is 0.11 W, the
switching term is 0.15 W and a constant 0.7 V is 2.5 W. A loss that does not shrink as the current falls
is the one that decides a top speed, because the top of a speed range is exactly where the current has
fallen.

Which device the drive uses therefore decides which of these three terms matters, and the table is
the only place that is visible. A MOSFET bridge's drop is I*R, so it is the series row and it is
cheap at 8 mOhm. An IGBT or a diode bridge's drop is a constant of about 1 V to 2 V, and the same car
loses 6% to 12% of its top speed to it. The 95% efficiency row, which the last two sections have been
calling harsher than the physics, is in fact about the right number for a diode-drop bridge and an
order of magnitude too harsh for a MOSFET one - so "the ESC is 95% efficient" is not a wrong number,
it is a number about a different drive.

What the drop rows cannot say: 0.7 V and 1.4 V are assumed, not read from a datasheet, and a real
device's drop moves with current and temperature (a diode's logarithmically, an IGBT's by a few
hundred millivolts over its rated range), so a constant is a straight line through a curve. The drop
is also charged on every amp the motor draws, while a real bridge charges it on the conducting device
only and spends part of the period with the current in the body diode instead, where the drop is
larger; and the dead interval's own conduction is priced as its own row (`--esc-dead-time`), which
is how much of this constant could be dead time rather than conduction - 28 mV of the 700 mV at
1 us and 20 kHz.
Everything above is one motor. A fitted R and Ke describe the unit on the bench, and the car's
numbers are functions of exactly those two, so the question a buyer asks - will the one I get do
this - is a distribution, not a point. `spread` draws units inside an assumed tolerance and simulates
each one:

```bash
python3 -m drivelab spread --fit results/fit_results.json
```

```
| what | p5 | median | p95 | nominal |
| --- | --- | --- | --- | --- |
| top speed, km/h | 36.93 | 37.74 | 38.68 | 37.83 |
| 0-10 m/s, s | 1.308 | 1.344 | 1.426 | 1.342 |

200 units, resistance within +/-10% and Ke within +/-3% of the fitted values, drawn
uniformly. The top speed spans 36.93 to 38.68 km/h (p5 to p95) around a nominal 37.83, and
the 0-10 m/s time spans 1.308 to 1.426 s. No unit in 200 missed the target speed: at these
tolerances the spread moves the numbers without moving the verdict.
```

The tolerance is the assumption: 10% on the winding resistance and 3% on Ke, drawn uniformly, which
is a bound rather than a distribution because nobody here measured the shape. Inside it the top speed
spans 36.93 to 38.68 km/h and the 0-10 m/s time 1.308 to 1.426 s, and no unit in 200 misses the
target.

## The shape inside the tolerance, which the bound does not fix

The paragraph above says the tolerance "is a bound rather than a distribution because nobody here
measured the shape". That sentence hides two assumptions in one, and they are not worth the same. The
bound is the one that matters for whether a unit meets the target; the shape inside it decides how
wide the p5-to-p95 envelope looks. `spread-shape` draws the same 200 units, at the same 10% on R and
3% on Ke, three ways - uniformly, from a normal truncated at the bound (the shape a screened process
has), and two-point at the corners, which is what a bound is when nothing is known about the process
at all:

```bash
python3 -m drivelab spread-shape --fit results/fit_results.json
```

```
| shape inside the tolerance | top speed p5 | p95 | width | 0-10 m/s p5 | p95 | width | units missing the target |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| uniform | 36.93 km/h | 38.68 km/h | 1.76 km/h | 1.308 s | 1.426 s | 0.118 s | 0 of 200 |
| normal | 37.32 km/h | 38.29 km/h | 0.97 km/h | 1.318 s | 1.384 s | 0.066 s | 0 of 200 |
| corner | 36.71 km/h | 39.03 km/h | 2.33 km/h | 1.292 s | 1.493 s | 0.201 s | 0 of 200 |
```

The envelope moves by a factor of 2.4 between the narrowest and the widest shape at the same bound:
0.97 km/h of top speed and 0.066 s of launch time under the truncated normal, 2.33 km/h and 0.201 s
with every unit at a corner. So the p5-to-p95 numbers in the section above are a property of the
uniform draw as much as of the tolerance, and quoting them without the shape was quoting one of three
answers a factor of two apart.

The verdict does not move at all. No unit in any of the three misses the target speed, because the
target sits 3 km/h below the worst corner the tolerance allows - and that is the useful separation:
the bound decides whether the design clears the target, the shape decides how much margin the table
claims around it. A tolerance quoted with a shape it does not have is a table pretending to a
precision the process has not been measured to.

That is worth putting next to the other uncertainty in this repository, because the two are different
in size and in kind. The fit's own standard error is worth about 4% of the top speed on the best motor
and about 20% on a typical one (`sensitivity`), so the model's uncertainty about the motor is several
times the motor's variation between units. The unit you buy is more predictable than the fit that
describes it - which is the useful way round: more bench data would narrow the second number, and
nothing here would narrow the first.


### The dead interval's share of that constant

A leg cannot switch instantly: both devices are off for the dead time, and while they are the current
freewheels through a diode. That costs the diode's forward drop for `2 * t_dead` of every period,
which averages to a constant voltage `diode_v * 2 * t_dead * f` in series - the same shape as the
device drop and, at 1 us and 20 kHz, 4% of its size. `--esc-dead-time` prices it as its own row so it
is not silently folded into the constant:

```bash
python3 -m drivelab esc-loss --esc-drop 0.7 --esc-dead-time 1e-6 --switch-hz 20000
```

```
| drive model | top speed | against lossless | 0-10 m/s | against lossless |
| --- | --- | --- | --- | --- |
| 100% efficiency | 37.83 km/h | +0.0% | 1.342 s | +0.0% |
| 98% efficiency | 37.10 km/h | -1.9% | 1.410 s | +5.1% |
| 95% efficiency | 36.01 km/h | -4.8% | 2.201 s | +64.0% |
| 90% efficiency | 34.19 km/h | -9.6% | never reaches it | - |
| 85% efficiency | 32.36 km/h | -14.5% | never reaches it | - |
| dead time 1 us (28 mV) | 37.74 km/h | -0.2% | 1.348 s | +0.4% |
| 0.7 V device drop | 35.54 km/h | -6.1% | never reaches it | - |
| 20 kHz @ 60 ns (99.64%) | 37.70 km/h | -0.3% | 1.351 s | +0.7% |
```

The dead interval is worth 28 mV against the 700 mV row beside it, so it costs 0.2% of top speed
where the device drop costs 6.1% - a twenty-fifth of the effect. That is the useful answer to a
question the section above left open: folding it into the constant was harmless at this car's
currents, and the constant is the device's conduction, not the dead time. It is not always harmless:
the dead interval scales with frequency and with the diode's drop, and an IGBT bridge at 40 kHz with
a 2 V part would be 160 mV, a quarter of a MOSFET bridge's whole conduction loss.

What the row cannot say: the dead time is assumed, and a real bridge's is set by its gate drive and
chosen to avoid shoot-through rather than measured here; the diode's drop is assumed and moves with
current; and the loss is charged on the average current the model carries, so the part of a period
where the current is small and the diode drop dominates is not resolved.
Every number in this section is produced by an assumption: rolling resistance, drag coefficient,
frontal area, drivetrain efficiency, traction. None of them was measured on a car. Rather than say
"it is all uncertain", `assumptions` moves one at a time by 20% and reports what the car does:

```bash
python3 -m drivelab assumptions --fit results/fit_results.json --rank 0
```

```
| assumption | change | value | top speed | change | 0-10 m/s | change |
| --- | --- | --- | --- | --- | --- | --- |
| crr | -20% | 0.016 | 37.86 km/h | +0.1% | 1.33 s | -0.5% |
| crr | +20% | 0.024 | 37.80 km/h | -0.1% | 1.35 s | +0.6% |
| cd | -20% | 0.72 | 38.19 km/h | +1.0% | 1.30 s | -2.8% |
| cd | +20% | 1.08 | 37.48 km/h | -0.9% | 1.39 s | +3.4% |
| area_m2 | -20% | 0.04 | 38.19 km/h | +1.0% | 1.30 s | -2.8% |
| area_m2 | +20% | 0.06 | 37.48 km/h | -0.9% | 1.39 s | +3.4% |
| drivetrain_eff | -20% | 0.72 | 37.36 km/h | -1.2% | 1.44 s | +7.2% |
| drivetrain_eff | +20% | 1.08 | 38.15 km/h | +0.9% | 1.30 s | -2.8% |
| traction_mu | -20% | 0.72 | 37.83 km/h | +0.0% | 1.69 s | +25.9% |
| traction_mu | +20% | 1.08 | 37.83 km/h | +0.0% | 1.14 s | -15.4% |

Reference run 37.83 km/h and 1.34 s to 10 m/s. The two columns have different levers, and that is the point. Top speed is barely moved by any of these assumptions - the largest, drivetrain_eff at -20%, is worth -1.2% - because at the top the car is limited by the motor's back-EMF and the bus, not by the air. The 0-10 m/s time is a different story: traction_mu at -20% moves it 25.9%, because the launch is traction-limited and that coefficient is a guess. So the number to argue about is the one in the second column, not the drag model.
```

Two things follow from that. The top speed is robust to the vehicle assumptions and fragile for a
different reason, the fit's own error, which `sensitivity` reports at 4% on the best motor and 20% on
a typical one: the aerodynamics are not what to argue about. And the acceleration time is a traction
number, so anyone quoting 0-10 m/s from this repository is quoting the guess in `traction_mu`.


### Why the switching term has no duty dependence

The last gap the section named is that the switching loss is charged the same way at every duty,
which a real bridge is not. Writing it down shows the answer is in the model rather than in the
numbers: the ripple inside a period is a triangle, and a triangle's mean is the mean of its two
extremes, so the two edges of a period carry the same pair of currents whichever way the duty splits
the period. Since the loss is linear in the edge current, the two edges' losses sum to the same
number at every duty:

```bash
python3 -m drivelab esc-loss --switch-edges --current 30
```

```
| duty | edge currents | their sum | switching loss |
| --- | --- | --- | --- |
| 0.1 | 27.0 A, 33.0 A | 60.0 A | 2.40 W |
| 0.3 | 27.0 A, 33.0 A | 60.0 A | 2.40 W |
| 0.5 | 27.0 A, 33.0 A | 60.0 A | 2.40 W |
| 0.7 | 27.0 A, 33.0 A | 60.0 A | 2.40 W |
| 0.9 | 27.0 A, 33.0 A | 60.0 A | 2.40 W |

At 30 A mean with 20% ripple the two edges of a period carry the same pair of currents at
every duty, so the loss is flat: 2.40 W from 10% to 90%. That is not a property of a bridge,
it is a property of this model - the loss is linear in the edge current and a triangle's
mean is the mean of its extremes, so splitting the period differently cannot change the sum.
A real duty dependence needs a nonlinearity: output capacitance, reverse recovery, or
discontinuous conduction where the current reaches zero before the next edge, none of which
is modelled here.
```

Flat at 2.40 W from 10% to 90% duty, and it would be flat at any ripple: that is a property of a loss
proportional to current, not of a bridge. A real duty dependence needs a nonlinearity - output
capacitance, reverse recovery, or discontinuous conduction where the current reaches zero before the
next edge - and none of those is in this model. The one place the model does break is visible in its
own numbers: below a mean current of half the ripple the low edge current goes negative, which is
the discontinuity showing up as an impossible number rather than as a loss.

So the honest statement for a reader is that the switching row is a duty-independent estimate, right
to about the ripple fraction, and a drive working at light current or at the extremes of the duty
range is outside it.

### The duty dependence is in the throughput, not in the loss

The entry above ends by naming what would give the loss a duty dependence: a nonlinearity. That is
true of the loss, and it left the obvious question unasked - a drive at part throttle does not pass
part of the power at full efficiency, it passes *less* power through the *same* bridge. The
switching loss is a wattage set by the current, the bus and the edge time; the throughput is
`V I D`. So the efficiency of the bridge falls with duty even when every loss in it is constant, and
that is the dependence a car spends its time in: a cruise is 10 or 20% duty, not 90.

```bash
python3 -m drivelab esc-duty --current 30
```

```
| duty | throughput | switching | conduction | drive efficiency |
| ---: | ---: | ---: | ---: | ---: |
| 0.1 | 33.3 W | 2.40 W | 3.60 W | 84.7% |
| 0.3 | 99.9 W | 2.40 W | 3.60 W | 94.3% |
| 0.5 | 166.5 W | 2.40 W | 3.60 W | 96.5% |
| 0.7 | 233.1 W | 2.40 W | 3.60 W | 97.5% |
| 0.9 | 299.7 W | 2.40 W | 3.60 W | 98.0% |

| duty | throughput | switching | diode | drive efficiency |
| ---: | ---: | ---: | ---: | ---: |
| 0.1 | 33.3 W | 2.40 W | 18.90 W | 57.2% |
| 0.3 | 99.9 W | 2.40 W | 14.70 W | 82.8% |
| 0.5 | 166.5 W | 2.40 W | 10.50 W | 91.0% |
| 0.7 | 233.1 W | 2.40 W | 6.30 W | 95.0% |
| 0.9 | 299.7 W | 2.40 W | 2.10 W | 97.4% |
```

The synchronous bridge passes 33.3 W at a tenth duty and 299.7 W at nine tenths, and loses 6.00 W
either way: the switching loss does not care how long a device conducts, and the two devices between
them cover the whole period, so their `I^2 R` does not care which one is on. The drive is therefore
84.7% efficient at the bottom of the range and 98.0% at the top, and nothing about the bridge changed
between the two rows - only how much power went through it. A body diode instead of a synchronous low
side adds a second, real duty dependence, in the opposite direction: the diode carries the current
for `1 - D` of the period, so its loss falls as the duty rises, 18.90 W against 2.10 W. The two
effects pull the same way on efficiency, so a non-synchronous drive is worse at part throttle twice
over: 57.2% against 97.4%.

What this does not do is give the switching loss itself a duty dependence, which still needs output
capacitance, reverse recovery or discontinuous conduction. It prices the dependence a bridge has
without any of them, and it says that a drive quoted at one efficiency is quoting the duty it was
measured at.

Two of the numbers are assumptions rather than measurements, as everywhere in this section: 4 mOhm
per device and a 0.7 V body diode. The efficiency table moves with them roughly as their ratio to the
throughput, so at a tenth duty a 2 mOhm bridge is worth about 2 points and an 8 mOhm one costs about
5.
The traction cap is a force, the drive is a torque, and they cross somewhere in the launch. `launch`
runs the same car at three traction coefficients and reports when the cap lets go, how long it was
holding, and what the 0-10 m/s time costs at each:

```bash
python3 -m drivelab launch --fit results/fit_results.json --rank 0
```

```
T-Motor IT'S 2306.5, 1.20 kg car, 6.0:1 gear, 35 mm wheel, 11.1 V battery, 30 A limit.
The launch is a traction problem until the cap lets go, then a motor problem:

| traction coefficient | 0 to 10 m/s | traction-limited | cap lets go at | vs 0.9 |
| --- | --- | --- | --- | --- |
| 0.70 | 1.742 s | 1.635 s | 34.66 km/h | +29.8% |
| 0.90 | 1.342 s | 1.160 s | 33.16 km/h | +0.0% |
| 1.10 | 1.118 s | 0.881 s | 31.64 km/h | -16.7% |

The coefficient is a guess - nobody measured a tyre here - and the table says what the guess
is worth: the cap holds for most of the run to 10 m/s, and moving mu by 20% either way moves
that time by a sixth to a third. The cap lets go at a speed rather than a time, and that
speed barely moves with mu, because it is where the motor's torque finally drops under the
tyre's - which is why this assumption is a lever on the launch and not on the top speed.
```

At the default coefficient the cap holds for 1.160 s of the 1.342 s it takes to reach 10 m/s, so the
first 86% of that launch is the tyre's answer and only the last 0.18 s is the motor's. The cap lets go
at a speed rather than a time - 33.16 km/h - and that speed barely moves when the coefficient does
(34.66 km/h at 0.70, 31.64 km/h at 1.10), because it is the point where the motor's torque finally
falls under the tyre's. That is the mechanism behind the table above: a wrong `mu` changes how long
the launch spends pinned at the cap, not where the cap releases, which is why it moves the 0-10 m/s
time by a sixth to a third and the top speed by nothing at all.

Writing this exposed a wrong number in the simulation. `simulate` reported
`traction_limited_at_start`, and it read `False` on a launch that is traction-limited from its first
millisecond, because the flag was taken from the loop's last iteration rather than its first. The
field now records the first step. Nothing in the README or the tests read it, so no published number
moved, but it was wrong, and it is the field a reader would reach for to check exactly this claim.

### The mass the car does not have

Everything in this section treats the car as a point mass. Nothing in it turns: the rotor spins at the
gear ratio times the wheel speed, the wheels spin, and the energy that takes is in none of the numbers
above. That is not a small omission here, because the rotor is referred to the wheel axle through the
square of the gear ratio and divided by the square of the wheel radius. At gear 6 and a 35 mm wheel,
one gram-centimetre squared of rotor inertia (1e-7 kg m2) weighs like 2.9 g at the wheel, and the
wheels have to be spun up as well.

`python3 -m drivelab inertia` runs the same car with one rotating part added at a time, and prints the
mass each one acts like:

```bash
python3 -m drivelab inertia --fit results/fit_results.json --rank 0
```

```
| rotating part | inertia | acts like extra mass | top speed | change | 0-10 m/s | change |
| --- | --- | --- | --- | --- | --- | --- |
| none | 0 | 0 g | 37.83 km/h | - | 1.34 s | - |
| rotor | 1e-06 kg m2 | 29 g | 37.83 km/h | 0.0% | 1.37 s | +2.5% |
| rotor | 2e-06 kg m2 | 59 g | 37.83 km/h | 0.0% | 1.41 s | +4.9% |
| rotor | 4e-06 kg m2 | 118 g | 37.83 km/h | 0.0% | 1.47 s | +9.8% |
| rotor | 8e-06 kg m2 | 235 g | 37.83 km/h | 0.0% | 1.60 s | +19.6% |
| 2 wheels | 1e-05 kg m2 each | 16 g | 37.83 km/h | 0.0% | 1.36 s | +1.3% |

Reference run 37.83 km/h and 1.34 s to 10 m/s. The top speed does not move at all - the rotating parts change how long the car takes to get there, not how fast it ends up - and the launch is where it shows: a rotor of 8e-06 kg m2 acts like 235 g of extra mass and costs 19.6% of the 0-10 m/s time. The rotor outweighs the wheels by 14.4x, because the rotor is referred to the wheel axle through the square of the gear ratio: 2 wheels of 1e-05 kg m2 each are worth 16 g, and the same rotor is worth 235 g.

Every inertia in that table is assumed. No motor datasheet here states a rotor inertia, and the wheel figure is a guess at what a 35 mm wheel weighs and where. The default is zero, so every other number in this repository is the point-mass case: these rows say how much that omission could be worth, not what this car does.
```

The default is zero, so nothing else in this repository moved when the term was added. The demo page
carries its own copy of the model and carries the same term, behind a rotor-inertia slider in
g cm2 (1 g cm2 = 1e-7 kg m2): set it to 40 and the 0-10 m/s card goes from 1.34 s to 1.47 s while the
top speed does not move. The page's slider is the rotor alone - the wheels are a further 16 g at the
defaults - and `tools/parity_check.py` now runs three of its eighteen cars with a rotor in them, so
the two copies are compared where the term binds and not only where it is zero.

## Which of the 51 groups are usable

The report above shows the best twelve and the worst five. That answers "how good is the best
motor", not "which motor do I build the car on". `python3 -m drivelab audit` answers the second one:
it puts the three pieces of evidence that already exist per group side by side and counts how many
clear every bar.

| bar | groups passing | median held-out error, passing | failing | separates? |
| --- | --- | --- | --- | --- |
| plane residual under 2% of bus voltage | 4 of 51 | 0.8% | 13.2% | yes |
| one battery voltage (pooled within 5%) | 21 of 51 | 3.5% | 19.7% | yes |
| `Ke` standard error under 10% | 27 of 51 | 8.5% | 15.6% | yes |
| `R` standard error under 25% | 18 of 51 | 6.4% | 12.1% | yes |
| held-out propeller within 10% | 25 of 51 | - | - | the outcome, not a predictor |

**3 of the 51 groups clear all five.** Those three are T-Motor IT'S 2306.5, T-Motor IT'S 2208 and VCI
HOBBY Yuki Savage 2207, and they are the same three the held-out score ranks best. The audit reaches
that without looking at the score for four of its five bars, so the agreement is a check rather than
a restatement.

The residual bar is the strictest, so the same funnel is printed at three of them: 1% of bus gives 2
usable groups, 2% gives 3, 5% gives 5.

Why the rest fail is a separate question from how badly, and the committed results answer it. If the
leftover tracked current, the lumped model would be missing a term that scales with current - a
series drop, saturation - and adding that term would fix the group. It does not: the median
correlation between the residual and the measured current is 0.18 across the 51 groups, and none
exceeds 0.5. If one bench row dominated the RMS, the fix would be to drop that row. That does not
show up either: the median ratio of largest residual to RMS is 2.36, where ordinary scatter over this
many rows gives about 2.72, and no group is above 4. The leftover is diffuse scatter with no
structure along the regressor the fit uses and no dominant row, so there is nothing left for a better
fit to find. That is the same conclusion the voltage-spread bar reaches from the other side: what
these groups pool is the problem, not what the fit does with it.

 Loosening it tenfold does not rescue the dataset, because the
other bars are already doing most of the cutting. What limits this repo is not the plane fit, it is
that for most groups the fit's own standard errors are large: the median group pins `Ke` to 9% and
`R` to 33%, so its car number is worth about a tenth of a km/h digit, as the sensitivity table above
says from the other direction.

<p align="center">
  <img src="results/audit.png" alt="left: how many of the 51 fitted groups survive each requirement; right: the residual of the measured rows against the held-out error" width="900">
</p>

The right panel is the reason the first bar is worth having: groups whose measured rows scatter off
the fitted plane are the groups whose held-out prediction misses, and the relationship holds over two
decades of error. The four bars are stated policy, not measurements, which is why the command prints
the pass and fail medians next to each one: a bar that stopped separating the two would show up there
instead of being quietly trusted.


## The thermal limit

The fit gives a winding resistance, and the resistance is what heats the winding, so one number
the rest of the tool cannot give falls out of it: how much current a motor can hold forever.

```
I_cont = sqrt((T_max - T_amb) / (R * R_th))
```

```bash
python3 -m drivelab thermal --peak 30
```

```
Winding 25 to 120 C, thermal resistance 2.0 K/W (assumed), resistance measured.

| motor | R (mOhm) | fit error | continuous, cold R | continuous, hot R | duty at 30 A, hot R | duty at 30 A, cold R |
| --- | --- | --- | --- | --- | --- | --- |
| T-Motor IT'S 2306.5 | 160.3 | 0.6% | 17.2 A | 14.7 A | 24% | 33% |
| T-Motor IT'S 2208 | 147.9 | 0.7% | 17.9 A | 15.3 A | 26% | 36% |
| VCI HOBBY 2207 LT - (Fire) | 172.4 | 0.9% | 16.6 A | 14.2 A | 22% | 31% |
| VCI HOBBY Yuki Savage 2207 | 133.9 | 1.1% | 18.8 A | 16.1 A | 29% | 39% |
| T-Motor F1203 | 512.2 | 1.6% | 9.6 A | 8.2 A | 8% | 10% |
| CNHL SpeedyPizza AxisFlying Diavola 2207 | 54.8 | 1.6% | 29.4 A | 25.1 A | 70% | 96% |
| VCI HOBBY Spark 2208 | 150.6 | 1.8% | 17.8 A | 15.2 A | 26% | 35% |
| VCI HOBBY VCI Spark 2207 Pro | 43.6 | 2.2% | 33.0 A | 28.2 A | 88% | 100% |

Thermal time constant 16.0 s (2.0 K/W into 8.0 J/K), so a short burst heats much less than the steady state above.
Resistance is measured; the thermal path is assumed. Copper gains 0.4% per degree, so the hot column is the self-consistent one.
```

The resistance column is measured, on a propeller, at the temperatures the bench ran at. The
thermal resistance and capacitance are **assumed**: 2 K/W and 8 J/K, which is a small outrunner
bolted to a plate, not something this repository measured. Change them with `--rth` and `--cth`
and the table moves. The hot column is the self-consistent one, since copper gains about 0.4% per
degree and the winding that reaches the limit has the resistance it has at that temperature.

There are two duty columns because this is easy to get wrong, and the first version of this table got
it wrong. The duty rule is average heating: the fraction of the time a peak may be applied is
`(I_cont / I_peak)^2`. Which continuous current goes in it matters. Against the cold rating the best
motor may run 30 A for 33% of the time; against the hot rating, which is the winding it actually has
when it is that hot, 24%. The cold column is the number you get if you forget the resistance rise, and
it is optimistic by nine points on this motor. On the CNHL SpeedyPizza the difference is the whole
answer: 96% of the time against the cold rating, 70% against the hot one.

<p align="center">
  <img src="results/thermal_derating.png" alt="left: continuous current against the assumed thermal resistance for the three best-fitting motors; right: the duty cycle falling with the square of the peak current" width="880">
</p>

<p align="center">
  <sub>Left: the assumed thermal resistance is the whole answer. At 2 K/W the best-fitting motor
  holds 17 A; at 1 K/W it holds 24 A and at 4 K/W only 12 A, from the same measured resistance.
  Right: the duty rule that follows from average heating.</sub>
</p>

Two things this does not know. It has no idea how the motor is mounted, so the assumed thermal
path is the weakest number in the table. And it says nothing about the driver, which has its own
limit and usually a lower one.

### The simulation now carries a winding

`sim` used to apply the current limit for the whole run as if the winding were cold. It now
integrates the winding temperature with the same first-order lump, so a run that asks for more
than the motor can hold is flagged against its own continuous rating instead of being simulated
as if heat did not exist:

```bash
python3 -m drivelab sim --thermal --current 30 --grade 30 --mass 6 --t-end 120
```

```
Winding starts at 25 C, thermal resistance 2.0 K/W and 8.0 J/K assumed, limit 120 C.
Continuous current for this motor (hot resistance): 14.7 A. The run asks for 30.0 A.
The winding passes 120 C at 48.6 s and ends at 130.3 C. That is a model output from an assumed
thermal path, not a measurement.
```

The current is capped by the drive limit and by the back-EMF, the resistance grows as the winding
heats (copper, 0.4% per degree), and the temperature is integrated at the same 1 ms step as the
vehicle. What the climb shows, at 6 kg and a 30 A limit:

| road grade | current at top speed | winding after 120 s | passes 120 C |
| --- | --- | --- | --- |
| 10% | 6.4 A | 38.7 C | no |
| 15% | 8.7 A | 51.8 C | no |
| 20% | 11.0 A | 70.3 C | no |
| 25% | 13.2 A | 95.8 C | no |
| 30% | 15.3 A | 130.3 C | 48.6 s |
| 40% | 19.2 A | 242.2 C | 14.9 s |

The interesting column is the first one. At 10% grade the vehicle is voltage-limited long before
it is current-limited: it pulls 6.4 A at top speed and the winding never gets near its rating. The
thermal limit only binds once the climb is steep enough to keep the current at the continuous
rating for minutes, which is why the same motor is fine on one road and not on another.

<p align="center">
  <img src="results/thermal_sim.png" alt="current and winding temperature against time on a 30% grade: the current falls from 30 A to a steady 15.3 A as the vehicle accelerates, and the winding crosses 120 C at 48.6 s" width="820">
</p>

<p align="center">
  <sub>One run, 30% grade, 6 kg, 30 A limit. The current drops to a steady 15.3 A as the vehicle
  picks up speed, just above the 14.7 A the winding can hold forever, and the temperature keeps
  climbing past the limit at 48.6 s. The temperature is the model; the resistance that feeds it is
  the measured one.</sub>
</p>

### The winding is bolted to something

One lump puts all the heat capacity in the winding, which is the fastest a winding can heat. A real
motor is a winding, an insulation layer and a case with mass, and the case is a heat sink on the way
to ambient. `--rth-wc` and `--cth-case` add that second node: the winding loses heat to the case
across a resistance, and the case loses it to ambient on its own capacity.

```bash
python3 -m drivelab sim --thermal --current 30 --grade 30 --mass 6 --t-end 120 \
        --rth-wc 0.5 --rth 1.5 --cth-case 40 --out /tmp/drivelab-two-node
```

```
Winding starts at 25 C on 0.5 K/W to a case at 25 C with 40.0 J/K of its own, the case 1.5 K/W to ambient, 8.0 J/K of winding, limit 120 C. Both resistances and both capacities are assumed.
Continuous current for this motor (hot resistance): 14.7 A. The run asks for 30.0 A.
The winding stays under the limit for the whole 120 s run: ends at 104.8 C.
```

The same climb, with the 2.0 K/W of the one lump split between the two resistances and the case's
capacity varied, each run taken to 600 s:

| winding to case | case to ambient | case capacity | passes 120 C | winding at 600 s | case at 600 s |
| --- | --- | --- | --- | --- | --- |
| 0 K/W (one lump) | 2.0 K/W | - | 48.6 s | 130.7 C | - |
| 0.5 K/W | 1.5 K/W | 8 J/K | 78.8 s | 130.7 C | 104.3 C |
| 0.5 K/W | 1.5 K/W | 40 J/K | 205.6 s | 130.6 C | 104.1 C |
| 1.0 K/W | 1.0 K/W | 40 J/K | 125.4 s | 130.7 C | 77.9 C |

Read the two columns on the right first: every split with the same total resistance ends at the
same 130.7 C, so the continuous rating does not move (14.7 A in all four rows) and the steady-state
answer was never the problem. What the second node changes is when: the one lump, with all the
capacity in the winding, is the fastest of the four to the limit at 48.6 s, and the same run with a
40 J/K case reaches it at 205.6 s. The gap between the two nodes is the number a single lump cannot
report: on the 1.0/1.0 split the winding runs 31 C above the case at 10 s and 50 C above it at
120 s, and the case sits at 69 C then and 78 C at steady state, which is the temperature a mount
would see.

The split and both capacities are assumptions like the rest of the thermal path, and two lumps are
still not a winding-to-case-to-mount chain. What is measured here is the resistance; the model that
turns it into a temperature is not.

### And the drive obeys it

Reporting the crossing is a warning; a drive acts on it. `--foldback` holds the current at the
continuous rating once the winding reaches the limit, so the run cannot end up somewhere no real
drive would go:

```bash
python3 -m drivelab sim --thermal --foldback --current 30 --grade 30 --mass 6 --t-end 120 --out /tmp/drivelab-foldback
```

```
Winding starts at 25 C, thermal resistance 2.0 K/W and 8.0 J/K assumed, limit 120 C.
Continuous current for this motor (hot resistance): 14.7 A. The run asks for 30.0 A.
The winding passes 120 C at 48.6 s and ends at 120.0 C. That is a model output from an assumed thermal path, not a measurement.
Fold-back engages at 48.6 s: the drive holds 14.7 A, the continuous rating, instead of the 30.0 A asked for.
Peak speed 12.6 km/h, final 0.0 km/h, i.e. it slides back to a stop. Without fold-back the same run ends at 10.6 km/h with the winding at 130.3 C.
```

That last line is the point. The unfolded run reports a car climbing a 30% grade at 10.6 km/h while
its winding sits at 130 C and still rising, and on a 40% grade it reports 4.6 km/h at 242 C. Neither
is a state a car reaches. The folded run holds the winding at the limit and the car slides back down
the hill instead, which is what the motor can actually do:

| road grade | without fold-back: top speed | winding after 120 s | with fold-back: peak speed | with fold-back: at 120 s | winding peak |
| --- | --- | --- | --- | --- | --- |
| 10% | 17.1 km/h | 38.7 C | 17.1 km/h | 17.1 km/h | 39.2 C |
| 20% | 14.4 km/h | 70.3 C | 14.8 km/h | 14.4 km/h | 70.3 C |
| 25% | 12.7 km/h | 95.8 C | 13.7 km/h | 12.7 km/h | 95.8 C |
| 30% | 10.6 km/h | 130.3 C | 12.6 km/h | 0.0 km/h, stalled | 120.0 C |
| 40% | 4.6 km/h | 242.2 C | 10.4 km/h | 0.0 km/h, stalled | 120.0 C |

Below 25% the two columns are identical, because the winding never binds: the grade is the only
thing limiting the car. At 30% the clamp of 14.7 A is just under the 15.3 A that climb needs, so the
car peaks at 12.6 km/h and then loses speed until it stops. The 40% row is the same story sooner.
The clamp current is the continuous rating at the hot resistance, which is the current that holds
that temperature by construction, so the folded winding settles at the limit rather than
oscillating around it.

Both tables are checked against `results/grade_sweep.json` by the test suite, cell by cell, so a
hand-edited number fails rather than ageing quietly. The sweep is rebuilt by `python3
tools/grade_sweep.py`.

This is a first-order stand-in for protection, not a model of one. A real controller integrates the
measured temperature, has hysteresis and a fold-back ramp, and usually derates the driver as well as
the motor. What this gets right is the direction: a run that asks for more current than the winding
can hold does not produce a car that keeps climbing.

### What the protection itself costs

The clamp above is the simplest protection there is: nothing happens until the winding reaches the
limit, and then the current is the continuous rating. A real loop does not work that way, and the
difference is measurable on the same run. `foldback` puts five of them through it:

```bash
python3 -m drivelab foldback --fit results/fit_results.json
```

```
| protection | peak winding | over 120 C | derating starts | current held |
| --- | --- | --- | --- | --- |
| latched clamp | 120.0 C | 0.0 s | 6.5 s | 14.7 A |
| clamp, 2 s response | 138.5 C | 113.5 s | 6.5 s | 14.7 A |
| integrator, 5 A/(K s) | 120.7 C | 0.5 s | 5.8 s | 14.7 A |
| integrator, 20 A/(K s) | 117.9 C | 0.0 s | 5.8 s | 14.7 A |
| integrator, 60 A/(K s) | 116.7 C | 0.0 s | 5.8 s | 14.7 A |

The latch sits exactly on the limit (120.0 C) because that is what it does: nothing happens
until the winding gets there. A two-second response lets it run to 138.5 C before the
current comes down, 18.5 K past a limit the protection is supposed to be holding. An
integrator starts derating at 5.8 s instead of 6.5 s and peaks at 116.7 C, under the limit,
because it acts on the temperature error rather than on the crossing.

What it costs: the integrator gives up current before it has to. All of these settle at the
same continuous rating, so the price is paid in the seconds before that, and a stiffer
integrator pays it earlier - 60 A/(K s) peaks lower than 20 and gets there sooner. The
threshold it acts on is assumed, like the thermal path itself: this is one lump with a
resistance and a capacitance nobody measured.
```

The two numbers that decide which of these a drive should have are the peak and the time above the
limit, and they are not the same question. A latch never exceeds the limit but has no idea it is
about to; a response time knows but arrives late, and 113.5 s above a limit is not a protection, it is
a note that the winding was over it. The integrator is the only one of the three that acts before the
crossing, which is why the peak comes out under the limit rather than at it - and the price, current
given up early, is invisible in this table because it is paid in the seconds before the crossing
rather than in the steady state every case reaches.

## Reproduce it

```bash
# 1. get the bench data (not vendored, see data/ATTRIBUTION.md). Pinned to the export these numbers
#    were measured on, by commit SHA: `main` moves, and every number below is a measurement of that
#    export and of no other. sha256 of the file this fetches:
#    94cbc12ccd62ba48752ac1bcc58d6fb2e7ef8b0189c2dee642c1ac375a8e5049 (export of 2026-12-19)
curl -L -o motors.json https://raw.githubusercontent.com/fpvdb/fpv-db-data/42030b2872de604e2a91245ce63754f3715ac364/motors.json

# 2. fit every motor, validate on a held-out propeller, write the report and the data
#    the report records the dataset's sha256; if the fetched file's hash is not the one the
#    report carries, fit refuses rather than silently re-measuring a different dataset
python3 -m drivelab fit --data motors.json --out results

# 3. simulate a car on the best-fitting motor
python3 -m drivelab sim --fit results/fit_results.json --battery 11.1 --gear 6 \
        --wheel 0.035 --mass 1.2 --current 30 --target 10

# 3b. how far the fit's own error moves that car's numbers
python3 -m drivelab sensitivity --fit results/fit_results.json --rank 0

# 3b1. and what it takes to hold the car still on a grade, for how long
python3 -m drivelab hold --mass 6 --grades 0 10 20 30 40

# 3b1. what a brake would have to hold instead, which is a force and not a thermal budget
python3 -m drivelab brake --mass 6 --grades 0 10 20 30 40

# 3b2. and how far each vehicle assumption moves them, one at a time
python3 -m drivelab assumptions --fit results/fit_results.json --rank 0

# 3b3. and what spinning up the rotor and the wheels would cost the launch
python3 -m drivelab inertia --fit results/fit_results.json --rank 0

# 3b4. the unit-to-unit tolerance drawn three ways, which is where results/spread_shape.json comes from
python3 -m drivelab spread-shape --fit results/fit_results.json --json > results/spread_shape.json

# 3c. the same car on a climb, with the winding temperature integrated
python3 -m drivelab sim --fit results/fit_results.json --battery 7.4 --gear 8 \
        --wheel 0.035 --mass 6 --current 30 --grade 30 --t-end 60 --thermal
#    the committed thermal artifact is the 120 s run, not the 60 s one above: this is the command
#    that writes results/thermal_sim.json and results/thermal_sim.png
python3 -m drivelab sim --thermal --current 30 --grade 30 --mass 6 --t-end 120
#    add --foldback to see the drive hold the continuous rating instead of outrunning the winding
# 3e. the same run under five protections, so the overshoot each one allows is a number
python3 -m drivelab foldback --fit results/fit_results.json
# 3c2. the same climb with the winding coupled to a case instead of one lump
python3 -m drivelab sim --fit results/fit_results.json --battery 7.4 --gear 8 \
        --wheel 0.035 --mass 6 --current 30 --grade 30 --t-end 120 --thermal \
        --rth-wc 0.5 --rth 1.5 --cth-case 40 --out /tmp/drivelab-two-node

# 3d. the gear question backwards: which ratios reach a target speed
python3 -m drivelab gear --target 30 40 50

# 3e. which fitted groups are usable, and which bars say so
python3 -m drivelab audit --fit results/fit_results.json

# 3f. the two grade tables, from the simulation that produces them
python3 tools/grade_sweep.py

# 4. rebuild every figure in this README from the committed result files
python3 tools/make_figures.py

# 5. rebuild the demo page and the screenshot the README shows
python3 tools/build_demo.py
python3 tools/make_screenshot.py       # needs headless Chrome or Chromium

# 5b. check the page's own model against the Python one, on eight cars (needs node)
python3 tools/parity_check.py

# 6. tests, no pytest needed: every test_* function in the file runs, 187 of them
python3 tests/test_drivelab.py
```

The check that these are the numbers the current code produces: clone the repository, run the
generator above, and require `git status` empty. Nothing here is cached, so that re-simulates
every number rather than replaying a saved file.

Step 4 reads `results/fit_results.json` and `results/vehicle_sim.json` only, so the figures can be rebuilt without downloading the dataset. Step 2 reproduces the same numbers: the fit is deterministic. `results/thermal_sim.png` and `results/thermal_sim.json` come from step 3c itself, which is why they are not in step 4, and step 3d writes to `/tmp` so the foldback run does not overwrite them: the committed artifact is the plain thermal run at `--t-end 120`, and a test re-runs it and compares the numbers.

Requires Python 3.10+, numpy and matplotlib.

## Where the thermal capacity sits, which is worth more than the resistance split

The Limits used to say the thermal path is a chain this repository does not have: a winding-to-case split and
a case capacity, both assumed, and no mount at all. `thermal.three_node_advance` puts the mount in -
winding to case to mount to ambient, each with its own capacity - and `thermal-chain` asks the two
questions the two-node model already answered for the case, at a *fixed* total resistance of 2 K/W and
a *fixed* total capacity of 48 J/K, so only the placement changes. The loss is the 30 A, 6 kg hold on
this winding, 54 W.

```bash
python3 -m drivelab thermal-chain
```
```
| capacity in | total R (K/W) | total C (J/K) | loss | time to 120 C | winding settles | predicted rise |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| winding | 2.0 | 48.0 | 54.0 W | 198.3 s | 133.0 C | 108.0 K |
| even | 2.0 | 48.0 | 54.0 W | 127.7 s | 133.0 C | 108.0 K |
| mount | 2.0 | 48.0 | 54.0 W | 74.5 s | 133.0 C | 108.0 K |
| one lump, same capacity | 2.0 | 48.0 | 54.0 W | 203.2 s | 133.0 C | 108.0 K |
| one lump, default 8 J/K | 2.0 | 8.0 | 54.0 W | 33.9 s | 133.0 C | 108.0 K |
```

The settling column is the same number five times, and that is the first result: a chain in series
carries the same heat at every node at steady state, so the winding settles at the loss times the
*total* resistance - 108 K above ambient - whatever the split and whether or not there is a mount. The
time column is where the placement shows: 74.5 s with the mass at the mount against 198.3 s with it in
the winding, a factor of 2.7 at identical totals.

Two more things the table says. The one-lump model at the same 48 J/K reads 203.2 s, within 2.5% of
the winding-heavy chain - so adding nodes buys nothing while the mass is near the winding, and the
chain is only worth its extra state when the mass is away from it, which is 2.7 times in the other
direction. And the default 8 J/K lump this repository's tables use is 33.9 s: six times faster than
any chain that carries the real 48 J/K. That is the assumption the Limits flag, priced: the capacity
in the path is worth a factor of six in the answer, and where it sits is worth another factor of 2.7
on top of it.

What this does not do is measure any of it. All three resistances and all three capacities are still
assumptions; what the section adds is which of them the answer is sensitive to, and in which
direction - the total capacity for *when*, the total resistance for *where*, and the placement for
another factor on the time.

## The hot magnet pulls the other way, and it is worth 9.6% of the top speed

Temperature enters this repository through the winding resistance, and only with `--thermal`: a hot
winding loses torque to its own resistance. A hot magnet does the opposite. An NdFeB magnet loses
about 0.11% of its remanence per kelvin above 25 C, the motor constant `Ke` falls with it, and a motor
whose `Ke` is lower spins faster for the same volts while making less torque per amp. Nothing in the
vehicle model knew that, so every car number here is a cold-magnet number.

```bash
python3 -m drivelab magnet --fit results/fit_results.json --rank 0 \
        --battery 11.1 --gear 6 --wheel 0.035 --mass 1.2 --current 30 --target 10
```
```
| Magnet (C) | Ke (V s/rad) | Top speed | Change | 0 to 10 m/s |
| ---: | ---: | ---: | ---: | ---: |
| 25 | 0.005838 | 37.83 km/h | +0.0% | 1.34 s |
| 80 | 0.005485 | 39.88 km/h | +5.4% | 1.29 s |
| 120 | 0.005228 | 41.48 km/h | +9.6% | 1.28 s |
```

The resistance is held cold in every row, so the column is the magnet and nothing else. At the
winding's own 120 C limit the same car reaches 41.5 km/h where the tables say 37.8, and gets to
10 m/s in 1.28 s instead of 1.34. That is the opposite direction from the resistance, which costs
torque as it heats, and it is the larger of the two at speed: a car at the top of its thermal range is
faster than the cold number, which is the wrong direction for anyone who sized a pack or a fuse on it.

What this does not do: it is not a coupled thermal run. `--thermal` still integrates a winding
temperature from resistance, and the magnet temperature in the table is an input rather than the
winding's own, because the magnet and the winding are not the same node in this model - a real motor's
rotor runs hotter than its stator in a hub motor and cooler in some others. The coefficient is a
material number for NdFeB, and the motors in this dataset are not characterised by magnet grade.

## What the two halves are worth together, and the run where nothing stops them

The table above prices the magnet with the resistance held cold, which is the right way to isolate it
and the wrong way to size anything. `magnet-coupled` closes the loop the only way this model can: it
runs the car, takes the winding's own peak temperature, sets `Ke` at that temperature, and repeats
until the two agree. The magnet is assumed to sit at the winding's temperature - the worst case, and
the one a rotor with no separate cooling reaches.

```bash
python3 -m drivelab magnet-coupled --fit results/fit_results.json --rank 0
```
```
| iteration | magnet at | Ke | winding peak | top speed | 0 to 10 m/s |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 25.0 C | 0.005838 | 58.8 C | 37.22 km/h | 4.42 s |
| 1 | 58.8 C | 0.005621 | 61.4 C | 38.40 km/h | 3.88 s |
| 2 | 61.4 C | 0.005604 | 61.6 C | 38.49 km/h | 3.85 s |
| 3 | 61.6 C | 0.005603 | 61.6 C | 38.50 km/h | 3.85 s |
```

The 6 kg car on the flat with the protection on settles in three iterations at 61.6 C, and the two
effects together are worth more than either alone: the top speed goes 37.22 to 38.50 km/h, +3.4%, and
the 0-10 m/s time 4.42 to 3.85 s, -12.8%. The cold-magnet-with-a-hot-winding model this repository
used until now overstates the launch time by 13%, and the magnet-only table overstates the speed gain
because it puts the magnet at 120 C while the winding in this run never passes 62.

## The rotor's own loss, which puts the magnet above the divider

The divider above is what the winding's heat does to the rotor. The Limits used to say the rotor node has no
source of its own, and a real one does: the air in the gap drags on the rotor as `c_w omega^3`, and
the stator's ripple swings flux through the magnets as `c_e omega^2`. Both coefficients are assumed - a
real one is a rotor on a dyno - and the point is how far above the divider the source puts the magnet.

```bash
python3 -c "from drivelab import vehicle; print(vehicle.rotor_source_markdown(vehicle.rotor_source_rows()))"
```
```
<!-- rotor-source:start -->
| rotor speed | windage | eddy | rotor loss | the divider puts it at | its own loss adds | with the source |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1910 rpm | 0.016 W | 0.012 W | 0.028 W | 54.3 C | +0.11 K | 54.4 C |
| 3820 rpm | 0.128 W | 0.048 W | 0.176 W | 54.3 C | +0.70 K | 55.0 C |
| 7639 rpm | 1.024 W | 0.192 W | 1.216 W | 54.3 C | +4.86 K | 59.1 C |
<!-- rotor-source:end -->
```

The source is worth nothing at 1900 rpm and 4.9 K at 7600, where windage is five times the eddy term -
which is the shape to expect, since one goes as the cube of the speed and the other as the square. At
that speed the magnet sits at 59.1 C against the divider's 54.3, so the cold end of the range priced
above is 4.9 K too cold at the top of the motor's speed range, and the two ends now bracket the answer
from both sides.

## The other end of that worst case: a rotor with a path of its own

The coupled table above puts the magnet at the winding's own temperature because this package has no
rotor node. That is one end of the range, and it is the hot end. The winding's heat actually leaves
along two paths in parallel: through the stator to ambient, `R_wa`, and across the air gap to the
rotor, `R_wr`, from where it leaves through `R_ra`. The rotor's share of the winding's rise is a
divider,

```
T_r - T_a = (T_w - T_a) * R_ra / (R_wr + R_ra)
```

so `rotor-node` takes the winding peak the coupled run already produced and asks where the magnet
sits for four paths, then runs the car at each.

```bash
python3 -m drivelab rotor-node --fit results/fit_results.json --rank 0
```
```
<!-- rotor-node:start -->
| rotor path | rotor at | Ke | top speed | vs worst | 0 to 10 m/s | vs worst |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| no rotor path (the worst case) | 61.6 C | 0.005603 | 38.50 km/h | +0.00 | 3.852 s | +0.000 |
| air gap, 1 K/W | 54.3 C | 0.005650 | 38.24 km/h | -0.26 | 3.924 s | +0.072 |
| insulated shaft, 4 K/W | 43.3 C | 0.005720 | 37.85 km/h | -0.65 | 4.061 s | +0.209 |
| no path at all | 25.0 C | 0.005838 | 37.22 km/h | -1.28 | 4.416 s | +0.564 |
<!-- rotor-node:end -->
```

The whole range is 1.28 km/h and 0.56 s wide, and it brackets the answer rather than settling it: the
worst case is 3.3% optimistic on top speed against a rotor with no path at all, and an air gap of
1 K/W - a plausible small outrunner - sits 0.26 km/h into that. Two things this does not do. The
rotor has no loss source of its own here, only the winding's heat arriving through the gap, so a real
rotor's eddy and windage loss would put it above this divider. And the divider's parallel path would
also cool the winding, by `R_eff / R_wa` - 0.71 at 1 K/W - which is not priced in the coupled table
above because that table is what the committed numbers use.

The second case is the one worth keeping. Take the protection away and put the same car on a 30%
climb:

```
| iteration | magnet at | Ke | winding peak | top speed | 0 to 10 m/s |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 25.0 C | 0.005838 | 310.0 C | 14.76 km/h | never |
| 1 | 310.0 C | 0.004007 | 536.0 C | 0.00 km/h | never |
| 2 | 536.0 C | 0.002557 | 536.0 C | 0.00 km/h | never |
```

The iteration runs away, and it is the model saying what it does not have rather than what a car does.
Nothing here limits the winding temperature, so the winding goes to 310 C; the coupled magnet follows
it there, `Ke` collapses, the car stops climbing and the second iteration reports 536 C. An NdFeB
magnet is irreversibly demagnetised far below that, so this is not a prediction of a motor - it is the
absence of a demagnetisation limit and of any protection, made visible by the coupling. With `--foldback`
the winding is held at its rating and the first table is what happens instead.

## A load that is not a propeller

Every bench row in the dataset is a propeller at a battery voltage, and the Limits say so: the fit's
two numbers come from an equation with no load in it, so the parameters themselves transfer, and what
does not transfer is the validation. `drivelab/loadfamily.py` builds the other families from a motor
whose R and Ke are known - a winch at constant torque, a linear load, an inertia at launch - and this
is what happens when each of them is fitted on its own rows. The plant in all four is the same motor,
with one thing the fit cannot represent: a winding resistance that rises with current, 1% per amp,
which is what a real winding does and what a linear fit has no term for.

```bash
python3 -c "from drivelab import loadfamily as lf; print(lf.family_fit_markdown(lf.family_fit_case()))"
```
```
| load family | rows | current range | speed range | R error | Ke error |
| --- | ---: | ---: | ---: | ---: | ---: |
| propeller | 12 | 0.5 to 6.9 A | 6138 to 22813 rpm | +0.9% | +0.2% |
| constant | 48 | 1.9 to 12.1 A | 4795 to 23353 rpm | +13.2% | -0.1% |
| viscous | 48 | 1.9 to 8.1 A | 5300 to 23353 rpm | +9.5% | -0.0% |
| inertial | 48 | 5.9 to 18.1 A | 3973 to 22898 rpm | +19.5% | -0.4% |
```

The propeller fit is the best of the four and that is the trap, not the virtue: its rows run from 0.5
to 6.9 A, so the resistance it recovers is the resistance near that band, +0.9%. The inertia family
runs to 18 A, where the same winding is 18% more resistive, and a linear fit through those rows lands
19.5% high. Each family gives the right answer for its own corner of the plane and a different answer
for the others, which is what a local linearisation does when the physics underneath is not linear.

So the question a propeller-only validation answers is the coverage question, and it can be asked
directly - fit on propellers, then score the wheel rows and split them by whether they sit inside the
propeller training range:

```bash
python3 -c "from drivelab import loadfamily as lf; print(lf.transfer_markdown(lf.transfer_case(r_current_frac_per_a=0.01)))"
```
```
| load family | rows | inside the propeller range | outside it | speed error, inside | speed error, outside |
| --- | ---: | ---: | ---: | ---: | ---: |
| constant | 48 | 20 | 28 | 0.13% | 0.63% |
| viscous | 48 | 30 | 18 | 0.15% | 0.30% |
| inertial | 48 | 10 | 38 | 0.26% | 1.26% |
```

Inside the range the propeller-trained model is as good on a wheel as on a propeller, 0.13 to 0.26%,
because there the model error it cannot see has not moved. Outside it the error grows with how far out
the row is, and the family that reaches furthest - the inertia at 18 A, where only 10 of its 48 rows
are inside - is 1.26% against 0.26%, a factor of five for the same model and the same motor.

The numbers are small because the plant error is small: 1% per amp is a modest winding. What the table
establishes is the shape rather than the size, and the shape is what the real dataset shows at larger
amplitude - the held-out errors in the fit report are 10.4% inside the training range against 12.6%
outside it, and the worst group's 184.9% is a group whose own rows disagree rather than one that is
extrapolating. A wheel is not validated by any of this: it is a family this repository can now
construct, fit and score, and the claim it supports is the narrow one that the fit is a local
linearisation and the load family decides which corner it is local to.

## What the fit's current error is worth to the car

The current entry in the Limits ends with "read current as a direction, not a value", and the report
says why: the fit predicts current with a median error of 12.5 A. That is a warning about the fit
table. What it is worth to the two numbers this package publishes for a car is a separate question,
and this answers it by moving the current limit the car is simulated against by the error the fit
actually has, both ways.

```bash
python3 -c "from drivelab import current; print(current.current_error_markdown(current.current_error_case()))"
```
```
| current limit | top speed | 0-8 m/s | traction-limited to | current at top speed |
| ---: | ---: | ---: | ---: | ---: |
| 17.5 A | 33.69 km/h | 0.986 s | 31.96 km/h | 2.5 A |
| 24.0 A | 33.69 km/h | 0.986 s | 31.96 km/h | 2.5 A |
| 30.0 A | 33.69 km/h | 0.986 s | 31.96 km/h | 2.5 A |
| 36.0 A | 33.69 km/h | 0.986 s | 31.96 km/h | 2.5 A |
| 42.5 A | 33.69 km/h | 0.986 s | 31.96 km/h | 2.5 A |
```

Across the whole span the top speed and the launch time do not move at all, and the reason is in the
last two columns rather than in the size of the error: the launch is traction-limited to 31.96 km/h,
so the tyre is what sets it, and the current at top speed is 2.5 A, far under any limit in the table.
The current limit never binds on this car, so the fit's current error is worth nothing to its top
speed or its 0-8 m/s time.

That is the honest reading of the warning: it is about the fit table and about choosing a drive, not
about the car. Where it would bite is a cell whose launch is current-limited rather than
traction-limited, and the columns say which one this is rather than leaving the reader to guess.

## The demagnetisation limit is a temperature, not a current

The Limits say there is no demagnetisation limit, and that with the protection off the same iteration
runs to 536 C and zero speed - the model reporting its own missing limit. Here is the limit that is
missing. A sintered NdFeB grade loses about half a percent of its intrinsic coercivity per kelvin, and
the winding's current puts a field at the magnet proportional to it, so the current that would
demagnetise the rotor falls with temperature. The coupling is geometry nobody here measured, so it is
swept.

```bash
python3 -c "from drivelab import thermal as th; print(th.demag_markdown(th.demag_rows()))"
```
```
<!-- demag:start -->
| magnet temperature | coercivity | limit at 1 kA/m per A | limit at 2 | limit at 5 |
| ---: | ---: | ---: | ---: | ---: |
| 20 C | 955 kA/m | 955 A | 478 A | 191 A |
| 60 C | 745 kA/m | 745 A | 372 A | 149 A |
| 100 C | 535 kA/m | 535 A | 267 A | 107 A |
| 120 C | 430 kA/m | 430 A | 215 A | 86 A |
| 150 C | 272 kA/m | 272 A | 136 A | 54 A |
| 180 C | 115 kA/m | 115 A | 57 A | 23 A |
| 200 C | 10 kA/m | 10 A | 5 A | 2 A |
<!-- demag:end -->
```

Read against the currents this repository runs at, the answer is not the one the runaway suggests. At
30 A - the ESC sections' own operating point - nothing demagnetises the rotor until the magnet is
above about 170 C even with the tightest coupling in the table, and at the default 2 kA/m per amp the
limit at 150 C is still 136 A. So demagnetisation is not what would stop this car: the car's currents
are an order of magnitude below the limit at every temperature it reaches.

What is missing is a ceiling, and it is a temperature rather than a current. The coercivity line
reaches zero at 201.8 C, and past that there is no magnet to demagnetise - the material is gone rather
than weak. The 536 C the unprotected iteration reaches is 334 K past that point, which is why the
number should be read as the model running off the end of its own material model and not as a
prediction about a rotor. The useful addition is therefore the ceiling: a thermal model of a magnet
that has no upper temperature is not a conservative one.

## The hold time is a thermal path nobody measured

The hold section reports how long the winding lasts on a grade from a 2 K/W path and 8 J/K of copper
and iron, and neither number came off a bench. A winding heating at a constant loss is
`T(t) = Ta + P rth (1 - exp(-t / (rth cth)))`, so the sweep over those two is not a search: the time
inverts in closed form, and the two numbers do different things to it.

```bash
python3 -c "from drivelab import vehicle as V; import json; b=json.load(open('results/fit_results.json'))['rows'][0]; print(V.hold_thermal_markdown(V.hold_thermal_rows({'Ke': b['Ke'], 'R_ohm': b['R_mohm']/1000.0, 'vmax': 11.1/3**0.5}, battery_v=11.1, gear_ratio=5.0, wheel_radius_m=0.035, mass_kg=6.0)))"
```
```
<!-- hold_thermal:start -->
| thermal resistance (K/W) | thermal capacity (J/K) | hold time (s) | steady winding (C) | it can hold |
| ---: | ---: | ---: | ---: | :---: |
| 1 | 4 | - | 117.6 | yes |
| 1 | 8 | - | 117.6 | yes |
| 1 | 16 | - | 117.6 | yes |
| 2 | 4 | 6 | 210.2 | yes |
| 2 | 8 | 12 | 210.2 | yes |
| 2 | 16 | 23 | 210.2 | yes |
| 5 | 4 | 5 | 488.1 | yes |
| 5 | 8 | 9 | 488.1 | yes |
| 5 | 16 | 18 | 488.1 | yes |
| 10 | 4 | 4 | 951.2 | yes |
| 10 | 8 | 9 | 951.2 | yes |
| 10 | 16 | 17 | 951.2 | yes |

The capacity is a straight line and the resistance is not. At 2 K/W doubling the capacity
multiplies the hold time by 2.00x, 2.00x, because the time constant is their product and the
loss is fixed; the resistance moves the steady temperature instead, and it is the resistance
that decides whether a hold time exists at all - at 1 K/W the winding settles at 118 C and
never reaches the limit, so there is no hold time in that row whatever the capacity. The far
end of the table is not a machine: 10 K/W on this winding settles at 951 C, which is what
144 W of copper loss through a path that good would do and nothing a 30 mm motor has. So of
the two assumed numbers the K/W decides the answer and the J/K only scales it, and the K/W
is the one no bench measured.
<!-- hold_thermal:end -->
```

## Limits

- **The worst group is genuinely bad.** 184.9% held-out speed error means the model is useless for that motor. It happens when a motor's bench rows are internally inconsistent or cover too narrow a load range. It is reported, not hidden.
- **The magnet's own temperature is not in the model, and it pulls the opposite way to the
  resistance.** Temperature enters through the winding resistance and nothing else, so a hot magnet -
  an NdFeB rotor loses about 0.11% of its remanence per kelvin - is not in any car number here.
  `magnet` prices it with the resistance held cold: at 120 C the same car reaches 41.48 km/h against
  37.83, and 10 m/s in 1.28 s against 1.34. It is not a rotor node: `magnet-coupled` assumes the
  magnet sits at the winding's own temperature and iterates, which converges in three passes at 61.6 C
  on the 6 kg car and is worth +3.4% of the top speed and -12.8% of the 0-10 time together. That is
  the hot end of the range, and the section above prices the cold end: `rotor-node` gives the rotor a
  path of its own, a divider across the air gap, and the whole span between the two ends is 1.28 km/h
  and 0.56 s on that car. It is a rotor node with a source now
  (`rotor_loss_w`, the section above): windage as the cube of the speed and eddy as the square, which
  is worth 0.11 K at 1900 rpm and 4.9 K at 7600, so the divider is 4.9 K low at the top of the speed
  range and the two ends bracket the answer - and the parallel path that cools
  the rotor would also cool the winding, which the coupled table does not take. There is still no
  demagnetisation limit, and the section above adds it: coercivity against temperature, swept over the
  coupling. The answer is that it is a temperature and not a current for this car - at 30 A nothing
  demagnetises the rotor below about 170 C even at the tightest coupling, and at the default the limit
  at 150 C is 136 A - but the coercivity line reaches zero at 201.8 C, so the 536 C the unprotected
  iteration reaches is 334 K past the point where there is a magnet at all. A thermal model of a magnet
  with no upper temperature is not a conservative one.
- **The copper loss is charged on the mean current, and the drive is discontinuous where the car
  cruises.** `python3 -m drivelab ripple` prices it: in discontinuous conduction the current is a
  triangle from zero, so its RMS over its mean is `2 / sqrt(3 d)` - 3.65 at a tenth duty, 2.31 at a
  quarter - and the loss goes as the square, so at the 2.5 A the car spends its life at, a quarter
  duty's copper loss is 1.67 W where the mean current charges 0.31 W. The continuous rating moves with
  it: 30.82 A on the mean current, 13.35 A at a quarter duty, 8.44 at a tenth. At the 30 A launch
  current the two readings agree to 1%, because the ripple is a rounding error on that mean.
- **Current is not modelled well.** Resistance, back-EMF and nothing else; the fit's third number,
  the fixed offset V0, is left out of the car on purpose (`v0` prices it: 20 of 51 motors move the top
  speed by more than 1%, and several fitted V0 are negative, which is not a physical drop). The ESC's own losses are one number, `--efficiencies`, which scales the bus and is priced in `esc-loss`; its switching half has a model of its own now (`--switch-hz`, `--switch-s`), which is proportional to frequency and current and lands as the same bus scale, while the conduction half is a series resistance. Neither loss has a duty dependence, and `esc-duty` prices what that leaves: the dependence a bridge has without one is in the throughput, so at 30 A the synchronous bridge is 84.7% efficient at a tenth duty and 98.0% at nine tenths for the same 6.00 W of loss, and a body diode instead of a synchronous low side makes it 57.2% against 97.4%. A duty dependence in the loss itself still needs output capacitance, reverse recovery or discontinuous conduction. Reverse recovery and the capacitance are both in now (`python3 -m drivelab qrr`, `python3 -m drivelab coss`, the sections below): the capacitance is `C V^2 f`, the smallest of the three edge terms at full current (1.2% at 30 A and 2 nF) and the larger half of every edge below 0.37 A, and it is the only one that goes as the square of the bus - 9.0% of the edge loss on a 2S pack against 25.1% on a 6S one at 2.5 A. Discontinuous conduction is priced in the section below (`python3 -m drivelab dcm`): the boundary is half the ripple, `V D (1 - D) / (2 L f)`, which on a 10 uH winding at 20 kHz is 6.9 A at a half duty and 2.5 A at the ends of the range - so the 2.5 A this car draws at its top speed is inside discontinuous conduction everywhere it is not launching. The inductance is supplied and the losses here are continuous-conduction losses, so what the table gives is where the model stops applying and what would move that boundary, not what the loss is on the other side of it. The dead interval has a model of its own
  (`--esc-dead-time`, `--esc-diode-v`): the diode carries the current for `2 * t_dead` of every
  period, which averages to a constant `diode_v * 2 * t_dead * f` in series, priced as its own row in
  `esc-loss`. That is dead time's conduction and nothing else, and the device drop itself is still
  assumed. The drop is a curve rather than a constant in the section below
  (`diode_curve_sweep`): the intercept is what the dead-time row charges, the slope is a resistance
  in the path for `1 - D` of the period, and on a non-synchronous bridge at 30 A and a tenth duty
  the constant understates the diode's loss by 68.6% and the efficiency by 8 points. On the dead
  interval the slope is worth 0.32 mOhm, which is why the constant is the whole of that row. Reverse recovery is priced in the section below (`python3 -m drivelab qrr`): it is the same edge loss with `Qrr / I` added to the edge time, worth 2.7% of the edge loss at 30 A on a 50 nC device and 25% of it at 2.5 A, because the overlap falls with the current and the recovery does not. The bus can sag (`--pack-resistance`, section above) but the value is assumed, so it is off unless you ask for it - and the sweep above is the code's own now, out to a pack big enough that the car never reaches 10 m/s: 20 mOhm costs 0.6% of the top speed and 3% of the launch, 100 mOhm 3% and 27%. Temperature enters only through the winding resistance, and only when `--thermal` is on. Read current as a direction, not a value - and the section above prices what that direction is worth to the car: the fit's 12.5 A median error moves the top speed and the launch time by nothing at all, because the launch is traction-limited to 31.96 km/h and the current at top speed is 2.5 A, so the limit never binds. The warning is about the fit table and about choosing a drive, not about the car.
- **One load family, priced.** The bench rows are propellers, and the section above builds the three
  families this repository does not have and fits each of them: the parameters come back within a
  couple of percent of the truth on every family when the plant is exactly linear, and within a
  handful of percent when it is not, but each family's fit lands on the resistance of its own current
  band - +0.9% on the propeller's 0.5 to 6.9 A against +19.5% on an inertia's 18 A. So the fit is a
  local linearisation and the load family decides which corner it is local to; a propeller-only
  validation is a validation of that corner, which is what the original entry said in words and this
  one says in numbers. `R` and `Ke` come from a voltage equation that
  does not contain the load at all, so the parameters themselves transfer; what does not transfer is
  the validation, because every held-out error here is measured at propeller operating points - high
  current at low speed, current falling as the propeller unloads. A wheel behind a fixed gear sits
  somewhere else in that plane, and nothing in this repository measures a car.
- **Collinear groups fail, but they are not the worst rows here.** When a motor's rows come from one propeller at one voltage, `R` and `Ke` trade off and the fit can be badly wrong. The report lists the three worst groups with the propellers and battery voltages their fit saw, and none of the eight groups above 30% is a single-voltage group: their conditioning is ordinary, so the collinear explanation does not account for the 184.9% row. What does account for it is that the group's own rows disagree: its three propellers imply back-EMF constants 3.0x apart, and the per-propeller spread tracks the error over the dataset (rank correlation 0.71; median error 30.6% above 1.5x, 6.8% at or below it). Why those rows disagree is not in the dataset.
- **Holding still has two limits, and only one of them is about time.** The thermal one is below.
  `hold-sag` prices the other: at zero speed the pack's resistance is in series, and the current the
  hill needs must fit under the rail. On the 6 kg car's 30% hold that happens at about 160 mOhm of
  pack, ten times a realistic pack, so the thermal limit is the one that binds here.
- **Holding still is arithmetic, on an assumed thermal path.** `hold` reports the current a grade
  takes and how long the winding lasts at it, from the same 2 K/W and 8 J/K nobody measured here, so
  the 21 s at 30% on the 6 kg car is a model output and not a brake's rating - and the section above
  sweeps both constants, which puts the same hold anywhere from 7 s to forever. It is also a steady
  state: no controller, no holding strategy, and a real drive would use the brake for this - and the
  section above says what follows when the winding gives up: on a 30% grade the car reaches 1 m/s in
  0.38 s and has moved 1.31 m in the first second, the roll-back starts at the grade where the slope
  beats rolling resistance (`tan(theta) = crr`, 2% here) rather than at zero, and the brake that would
  hold it instead is a clamp force now (`brake_rows`, `python3 -m drivelab brake`, the section
  below): on the flat its requirement is zero because rolling resistance is on the car's side, and on
  a 40% grade it resists 20.8 N of the 23.0 N the drive does, which is 145 N of clamp force on the
  softest pad in the sweep and 81 N on the stiffest. Fade and which axle it is on are both in now
  (`brake-fade`, `brake-axle`, `brake-descent`, the section above), and so is the release time
  (`brake-release`); the release time is the same lag doing
  two jobs - on a drive that can hold the grade it costs 0.47 m of the launch and 0.59 J in the pad
  at a 0.3 s release, and on a drive that cannot it buys back 0.32 m of the roll-back.
- **The car does not spin anything up.** The simulation is a point mass, so the rotor, the gearbox
  and the wheels have no inertia unless you ask for it: every number above is the case where they
  weigh nothing. `inertia` prices the omission, and the omission is not small - a rotor of 4e-6 kg m2
  acts like 118 g on a 1.2 kg car and costs 9.8% of the 0-10 m/s time, and the top speed does not
  move at all. No datasheet here states a rotor inertia, so the table brackets the guess from 2.5% to
  19.6% instead of asserting one value.
- **No measured production spread.** One motor's bench data says nothing about another unit of the same model, so `spread` draws units inside an assumed tolerance - 10% on R, 3% on Ke - and reports the distribution: top speed 36.93 to 38.68 km/h and 0-10 m/s 1.308 to 1.426 s at p5 to p95 under a uniform draw, with none of 200 units missing the target. The tolerance is the assumption, and the shape inside it is not measured either: the section above draws it three ways at the same bound and the envelope moves by a factor of 2.4 (0.97 km/h of top speed under a truncated normal, 2.33 km/h with every unit at a corner), while the verdict - no unit misses the target - does not move at all. So the bound decides the verdict and the shape decides the margin quoted around it.
- **The vehicle is unvalidated.** No real vehicle, no dyno, no track time. 0 to 10 m/s and top
  speed are what the assumptions produce, nothing more. `assumptions` prices them one at a time:
  the top speed moves 1.2% at most, the 0-10 m/s time moves 26% on the traction coefficient alone. `launch`
  splits that time: at the default coefficient the cap holds for 1.160 s of the 1.342 s to 10 m/s,
  and it lets go at 33.16 km/h. The coefficient is still a guess nobody measured here.
- **The car numbers inherit the fit's uncertainty.** `Ke` is pinned to 1.1% for the best group and 9.0% at the median, so the top speed is worth about 4% on the best motor and about 20% on a typical one; `python3 -m drivelab sensitivity --rank N` prints the envelope for any group.
- **The thermal path is assumed, and the section above says which assumption matters.** The
  continuous-current table and the `--thermal` simulation use the measured resistance but a thermal
  resistance and capacitance nobody measured here (2 K/W, 8 J/K by default), so the winding
  temperature is a model output, not a reading. It is one lump by default and two nodes when you ask
  for them (`--rth-wc`, `--cth-case`), and `thermal-chain` adds the mount (`three_node_advance`):
  at fixed totals the settling temperature is the loss times the total resistance whatever the
  placement, the time to the limit spans 74.5 to 203.2 s with where the capacity sits, and the
  default 8 J/K lump answers in 33.9 s - six times faster than a chain carrying the 48 J/K this
  table assumes. The resistances and capacities themselves are still nobody's measurement. The second node moves when the limit arrives (48.6 s on one lump,
  205.6 s with a 40 J/K case on the same run), not where the winding settles (130.7 C either way).
  The simulation reports when the winding passes the
  limit, and with `--foldback` it derates to the continuous rating there. That derating has a
  response time, a release band and now an integrator on the temperature error
  (`--foldback-tau`, `--foldback-release`, `--foldback-integral`), and `foldback` prices all three:
  the latch holds the winding at 120.0 C, a 2 s response lets it reach 138.5 C and stay above the
  limit for 113.5 s of a 120 s run, and an integrator peaks at 116.7-120.7 C depending on its gain.
  The soft threshold the integrator acts on is assumed, so the shape of the protection is modelled
  here and the winding is not. The defaults
  are the instantaneous clamp. The response time is what lets the winding past the limit: on the
  30 A, 30% grade, 6 kg run above, the clamp peaks at 120.0 C, a 2 s protection at 123.0 C and a 5 s
  one at 125.8 C, and all three settle at the same 14.7 A rating. `--foldback-tau 2` reproduces it.

## Reverse recovery, the half of the edge loss that does not fall with the current

The Limits used to say reverse recovery is not modelled, and that the switching loss is the overlap alone.
Both halves of an edge are the same term with different physics: the overlap burns `V I t` and the
diode that was conducting hands over `V Qrr`, so a recovery charge is an edge time of `Qrr / I` added
to the overlap's `t`. That is the whole of it, and it is why the two behave differently.

```bash
python3 -m drivelab qrr
```
```
| recovery charge | switching loss | recovery loss | total | recovery's share | equivalent edge time |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0 nC | 1.20 W | 0.00 W | 1.20 W | 0.0% | 60 ns |
| 25 nC | 1.20 W | 0.02 W | 1.22 W | 1.4% | 61 ns |
| 50 nC | 1.20 W | 0.03 W | 1.23 W | 2.7% | 62 ns |
| 100 nC | 1.20 W | 0.07 W | 1.27 W | 5.3% | 63 ns |
| 200 nC | 1.20 W | 0.13 W | 1.33 W | 10.0% | 67 ns |

| mean current | switching loss | recovery loss | total | recovery's share |
| ---: | ---: | ---: | ---: | ---: |
| 1.0 A | 0.04 W | 0.03 W | 0.07 W | 45.5% |
| 2.5 A | 0.10 W | 0.03 W | 0.13 W | 25.0% |
| 5.0 A | 0.20 W | 0.03 W | 0.23 W | 14.3% |
| 10.0 A | 0.40 W | 0.03 W | 0.43 W | 7.7% |
| 30.0 A | 1.20 W | 0.03 W | 1.23 W | 2.7% |

At 30 A a 200 nC diode is worth 0.13 W against the overlap's 1.20 W, 10.0% of the edge loss,
and the two are the same term with an edge time of 67 ns instead of 60. The second table is
why that matters: the overlap loss falls with the current and the recovery loss does not, so
the two cross at 0.8 A - below that the diodes are the larger half of every edge, which is
the current a car spends most of its time at. None of it is in the car numbers unless the
switch model is asked for, and the device drop is still assumed.
```

## The diode's drop is a curve, and the constant is optimistic where it matters

The Limits used to say the diode's drop is a constant rather than a curve. A real device is `v0 + rd I`, and
the two halves land in different places. The intercept is the constant the drive section already
charges. The slope is a resistance in the path for however long that diode conducts - and on the
non-synchronous bridge it conducts for `1 - D` of the period, which is most of it at part throttle,
while the bridge's own resistance is there all period. So the curve adds a duty-dependent resistance
the model has no other way to express.

Three assumed devices - a silicon body diode, a Schottky in parallel with one, and a slow IGBT-class
part - at a tenth duty and at the two currents this repository's car actually runs at:

```bash
python3 -c "from drivelab import vehicle; print(vehicle.diode_curve_markdown(vehicle.diode_curve_sweep()))"
```
| device | forward drop | slope | current | diode loss, constant drop | diode loss, curve | the constant is | efficiency, constant | efficiency, curve |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| silicon body diode | 0.70 V | 5 mOhm | 2.5 A | 1.57 W | 1.60 W | +1.8% | 60.66% | 60.29% |
| silicon body diode | 0.70 V | 5 mOhm | 30.0 A | 18.90 W | 22.95 W | +21.4% | 57.22% | 53.50% |
| Schottky | 0.35 V | 8 mOhm | 2.5 A | 0.79 W | 0.83 W | +5.7% | 73.27% | 72.41% |
| Schottky | 0.35 V | 8 mOhm | 30.0 A | 9.45 W | 15.93 W | +68.6% | 68.31% | 60.30% |
| IGBT-class | 1.10 V | 20 mOhm | 2.5 A | 2.48 W | 2.59 W | +4.5% | 50.69% | 49.67% |
| IGBT-class | 1.10 V | 20 mOhm | 30.0 A | 29.70 W | 45.90 W | +54.5% | 48.26% | 39.09% |

At 30 A and a tenth duty the constant drop understates the non-synchronous bridge's diode
loss by 68.6% on the Schottky - 9.45 W against 15.93 - and the efficiency by 8.0 points,
68.31% against 60.30%. At 2.5 A the same slope is worth 1.8%, because a resistance needs a
current to be a loss. So the constant-drop model is not conservative: it is exact at zero
current and increasingly optimistic as the drive works harder, which is the opposite of the
way the other assumed numbers in this file fail.

On the dead interval the same slope is worth almost nothing, and for a reason the table
gives: the diode carries the current for only 4% of the period, so on the Schottky its slope
arrives as 0.32 mOhm of series resistance against a bridge whose own is 4 mOhm. The dead-
time row the drive section publishes is the intercept, and the intercept is 59% of the whole
curve at this switching frequency. That is the difference between the two places the diode
appears: one is in the path for a tenth of a period, the other for nine tenths of it.

The conclusion is one the other assumed numbers in this file do not have: the constant-drop model is
exact at zero current and grows optimistic as the drive works harder. On the dead interval, which is
the other place a diode appears, the same slope is worth a third of a milliohm, because the diode is
in the path for 4% of the period rather than 90% - and the dead-time row the drive section publishes
is the intercept, which is the whole of that row at this switching frequency.

## The bridge's own capacitance, which is the square of the pack and does not fall with the load

The Limits say a duty dependence in the loss itself needs output capacitance, reverse recovery or
discontinuous conduction, and that none of them is here. Recovery is priced in the section above; this
is the capacitance. Every edge charges a switch's output capacitance to the bus and every next edge
dumps it, so the loss is `C V^2 f` per leg - two edges of `0.5 C V^2` - and it does not care what the
current is. Against the overlap, which is `V I t f`, that makes it the third edge term, and the only
one whose size is set by the pack rather than by the load.

```bash
python3 -m drivelab coss
```
```
| output capacitance | switching loss | capacitance loss | total | its share | it wins below |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0.5 nF | 1.20 W | 0.00 W | 1.20 W | 0.3% | 0.09 A |
| 1.0 nF | 1.20 W | 0.01 W | 1.21 W | 0.6% | 0.19 A |
| 2.0 nF | 1.20 W | 0.01 W | 1.21 W | 1.2% | 0.37 A |
| 5.0 nF | 1.20 W | 0.04 W | 1.24 W | 3.0% | 0.93 A |
| 10.0 nF | 1.20 W | 0.07 W | 1.27 W | 5.8% | 1.85 A |

| mean current | switching loss | capacitance loss | total | its share |
| ---: | ---: | ---: | ---: | ---: |
| 0.5 A | 0.02 W | 0.01 W | 0.03 W | 42.5% |
| 1.0 A | 0.04 W | 0.01 W | 0.05 W | 27.0% |
| 2.5 A | 0.10 W | 0.01 W | 0.11 W | 12.9% |
| 5.0 A | 0.20 W | 0.01 W | 0.21 W | 6.9% |
| 10.0 A | 0.40 W | 0.01 W | 0.41 W | 3.6% |
| 30.0 A | 1.20 W | 0.01 W | 1.21 W | 1.2% |

| bus | switching loss | capacitance loss | total | its share |
| ---: | ---: | ---: | ---: | ---: |
| 7.4 V | 0.07 W | 0.01 W | 0.07 W | 9.0% |
| 11.1 V | 0.10 W | 0.01 W | 0.11 W | 12.9% |
| 14.8 V | 0.13 W | 0.03 W | 0.16 W | 16.5% |
| 22.2 V | 0.20 W | 0.06 W | 0.26 W | 22.8% |
| 25.2 V | 0.23 W | 0.08 W | 0.30 W | 25.1% |

At 30 A a 2.0 nF switch is worth 0.01 W against the overlap's 1.20 W, 1.2% of the edge loss, and it
wins below 0.37 A - the second table is where that matters, because the overlap falls with the
current and this does not. The third table is the one with a design consequence: at a fixed 2.0 nF
and 2.5 A the loss goes from 0.01 W at 7.4 V to 0.08 W at 25.2 V, the square of the pack, while the
overlap only doubles. In a synchronous bridge part of that energy goes into the opposite channel
rather than its heat sink, so these are upper bounds; what is not an upper bound is the scaling.
```

At 30 A a 2.0 nF switch is worth 0.01 W against the overlap's 1.20 W, 1.2% of the edge loss, so at
full current it is the smallest of the three terms and worth ignoring. The second table is where that
stops being true: the overlap falls with the current and this does not, so the two cross at 0.37 A and
below that the capacitance is the larger half of every edge. The third table is the one with a design
consequence, and it is why this belongs next to the pack rather than next to the FET: at 2.0 nF and
2.5 A the loss goes from 0.01 W on a 2S pack to 0.08 W on a 6S one, the square of the bus, while the
overlap only goes up with the first power - 9.0% of the edge loss to 25.1%. Frequency does not change
the share, because both terms are proportional to it, but it changes the watts: at 48 kHz the same
2.0 nF switch is worth twice what this table says.

Two things this does not claim. In a synchronous bridge some of that energy goes into the opposite
channel rather than its heat sink, so `C V^2 f` is an upper bound and a real bridge is between it and
zero. And the capacitance is a constant here, while a real MOSFET's falls steeply with the voltage
across it, so the number a datasheet quotes at one bias is not the number this equation wants.

## Discontinuous conduction, where the current reaches zero before the period ends

The Limits said discontinuous conduction was still absent, and it is the third of the three things a
duty-dependent loss needs. It also needs the one number this repository does not have: the winding's
inductance. In steady state the average voltage across that inductance is nothing, so while the high
side is on the voltage across it is `V (1 - D)` and while it is off `-V D`, and the swing within one
switching period is the same either way:

```
dI = V D (1 - D) / (L f)
```

Half of that is the boundary. Below it the mean current is less than half its own ripple, the current
reaches zero before the period ends, and the bridge is no longer doing what a continuous-conduction
model says it is doing. The criterion is a current and not a speed or a load, which is why this belongs
next to the light-load sections above rather than next to the motor.

```bash
python3 -m drivelab dcm
```
```
| duty | bus voltage across the winding | current ripple | discontinuous below | the same at half the inductance | the car at 2.5 A is |
| ---: | ---: | ---: | ---: | ---: | --- |
| 0.10 | 9.99 V | 5.0 A | 2.5 A | 5.0 A | continuous |
| 0.25 | 8.32 V | 10.4 A | 5.2 A | 10.4 A | discontinuous |
| 0.50 | 5.55 V | 13.9 A | 6.9 A | 13.9 A | discontinuous |
| 0.75 | 2.77 V | 10.4 A | 5.2 A | 10.4 A | discontinuous |
| 0.90 | 1.11 V | 5.0 A | 2.5 A | 5.0 A | continuous |

The boundary is half the ripple, so it is largest at a half duty - 6.9 A at 10 uH and 20 kHz - and
smallest at the ends of the range, 2.5 A at a tenth and at nine tenths, which is the car's own 2.5
A: continuous there by a tenth of a per cent and discontinuous everywhere between. So on this
winding the drive is discontinuous everywhere it is not launching: the current reaches zero before
the period ends, the bridge's conduction and switching losses are not the ones this file computes,
and the ripple formula stops being the peak current the moment the current clamps at zero. Halving
the inductance doubles the boundary, so the lever is inductance - and no datasheet in this
repository states one.
```

The car draws 2.5 A at its top speed and the boundary at a half duty on a 10 uH winding is 6.9 A, so
the drive is in discontinuous conduction everywhere it is not launching - which is the same operating
range the capacitance section already says the edge losses dominate in. What that costs is not in this
repository: the conduction and switching losses here are continuous-conduction losses, and the ripple
formula stops being the peak current the moment the current clamps at zero. What the table does give is
the lever and its size: the boundary is half the ripple, so it goes as the inductance and as the
switching frequency, and doubling either one halves it.

The inductance is supplied, like the thermal resistance and the pack's own resistance, and it is the
one of those three that changes an operating regime rather than a margin.

## The copper loss the mean current does not charge

Every copper loss in this file is `I^2 R` on the mean current, and the winding does not carry the mean
current. In continuous conduction it carries a triangle of peak-to-peak `V D (1 - D) / (L f)` riding on
the mean, so the mean square is `I^2 + dI^2 / 12`; in discontinuous conduction it carries a triangle
from zero, whose mean square is `I_pk^2 d / 3` against a mean of `I_pk d / 2` - a ratio of
`2 / sqrt(3 d)`, which is 1.15 at nine tenths of a duty and 3.65 at a tenth. Copper loss goes as the
mean square, so this is the factor the loss is out by, and the section above has already located the
regime: this drive is discontinuous everywhere the car is not launching.

```bash
python3 -m drivelab ripple
```
```
| duty | ripple | discontinuous below | mean current | mode | RMS over mean | copper loss, mean current | copper loss, the current it has | rise, either way |
| ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| 0.10 | 5.0 A | 2.5 A | 2.5 A | con | 1.15x | 0.31 W | 0.42 W | 0.6 K / 0.8 K |
| 0.10 | 5.0 A | 2.5 A | 5.0 A | con | 1.04x | 1.25 W | 1.35 W | 2.5 K / 2.7 K |
| 0.10 | 5.0 A | 2.5 A | 10.0 A | con | 1.01x | 5.00 W | 5.10 W | 10.0 K / 10.2 K |
| 0.10 | 5.0 A | 2.5 A | 30.0 A | con | 1.00x | 45.00 W | 45.10 W | 90.0 K / 90.2 K |
| 0.25 | 10.4 A | 5.2 A | 2.5 A | dis | 2.31x | 0.31 W | 1.67 W | 0.6 K / 3.3 K |
| 0.25 | 10.4 A | 5.2 A | 5.0 A | dis | 2.31x | 1.25 W | 6.67 W | 2.5 K / 13.3 K |
| 0.25 | 10.4 A | 5.2 A | 10.0 A | con | 1.04x | 5.00 W | 5.45 W | 10.0 K / 10.9 K |
| 0.25 | 10.4 A | 5.2 A | 30.0 A | con | 1.01x | 45.00 W | 45.45 W | 90.0 K / 90.9 K |
| 0.50 | 13.9 A | 6.9 A | 2.5 A | dis | 1.63x | 0.31 W | 0.83 W | 0.6 K / 1.7 K |
| 0.50 | 13.9 A | 6.9 A | 5.0 A | dis | 1.63x | 1.25 W | 3.33 W | 2.5 K / 6.7 K |
| 0.50 | 13.9 A | 6.9 A | 10.0 A | con | 1.08x | 5.00 W | 5.80 W | 10.0 K / 11.6 K |
| 0.50 | 13.9 A | 6.9 A | 30.0 A | con | 1.01x | 45.00 W | 45.80 W | 90.0 K / 91.6 K |
| 0.90 | 5.0 A | 2.5 A | 2.5 A | con | 1.15x | 0.31 W | 0.42 W | 0.6 K / 0.8 K |
| 0.90 | 5.0 A | 2.5 A | 5.0 A | con | 1.04x | 1.25 W | 1.35 W | 2.5 K / 2.7 K |
| 0.90 | 5.0 A | 2.5 A | 10.0 A | con | 1.01x | 5.00 W | 5.10 W | 10.0 K / 10.2 K |
| 0.90 | 5.0 A | 2.5 A | 30.0 A | con | 1.00x | 45.00 W | 45.10 W | 90.0 K / 90.2 K |

The factor is set by the conduction mode and the duty, not by the current, so the table has to be read
down its columns rather than across. At the launch current the two columns agree to 1%: 30 A on a
10 uH winding at 20 kHz is continuous, the ripple is 13.9 A against a 30 A mean, and `dI^2/12` is a
rounding error on `I^2`. At the 2.5 A the car spends its life at it is the other way round. There the
drive is discontinuous at every duty between a tenth and nine tenths, the current is a triangle from
zero, and the loss at a quarter duty is 1.67 W where the mean current charges 0.31 W - 5.4 times - and
the winding's rise is 3.3 K where the model says 0.6 K. At a half duty the factor is 1.63 and the
ratio 2.7.

That is the honest scope of every thermal number here. The winding temperature, the continuous rating
and the foldback threshold are all computed from `I^2 R` on the mean current, and where the drive is
discontinuous that understates the copper loss by a factor between 1.6 and 5.4 - not because the model
is wrong about the current it is given, but because the current the winding sees has a shape the mean
does not carry.

The continuous rating moves with it, and by more than the loss does, because the rating is a current
and the loss is a current squared. On this winding the mean-current rating is 30.82 A
(`sqrt(dT / (R Rth))` with the default 2 K/W and 0.05 ohm); charged on the current the winding actually
carries it is 8.44 A at a tenth duty, 13.35 A at a quarter, 18.87 A at a half and 25.32 A at nine
tenths - so
the rating a driver would read off this repository is 43% of the real one at a quarter duty and 82% of
it near full duty. Nothing in the model changes; what changes is which current the loss is charged on.

What is still outside it: the losses are still conduction losses, so on the discontinuous side the
numbers are what the mean square would be and not what a discontinuous bridge does with its dead
intervals, and the ripple is taken from the inductance and the switching frequency with no
saturation in it - a real winding's inductance falls with current, which raises the ripple exactly
where the current is largest and the loss is already largest.

## Data and licence

Bench data: the FPV-DB open dataset, CC BY 4.0, attribution to [fpv-db.com](https://fpv-db.com) required. Source, DOI, the exact snapshot and the fields used are listed in [data/ATTRIBUTION.md](data/ATTRIBUTION.md). The dataset is not vendored here; the tables, figures and GIF in this repository are derived from it and credit it.

Code licence: MIT, see [LICENSE](LICENSE).

## Layout

```
drivelab/data.py            dataset loading and cell coercion
drivelab/fit.py             least-squares motor model, prediction, scoring, prop split
drivelab/loadfamily.py      a non-propeller load family, and what fitting one does to the other
drivelab/current.py         what the fit's own current error is worth to the car
drivelab/thermal.py         continuous current and duty cycle from the measured resistance
drivelab/sensitivity.py     the fit's standard errors pushed through the vehicle simulation
drivelab/audit.py           which fitted groups are usable, and which bars say so
drivelab/gearing.py         which gear ratios reach a target speed, and the fastest one
drivelab/pick.py            which fitted motors reach a target at a given ratio, ranked by their fit
drivelab/vehicle.py         point-mass vehicle simulation
drivelab/report.py          report generation, held-out predictions
drivelab/jsonout.py         JSON written at the twelve significant digits a second machine reproduces
drivelab/__main__.py        CLI: fit, sim, launch, v0, hold, hold-sag, gear, pick, thermal, sensitivity, audit
tests/test_drivelab.py      runs without pytest
tools/make_figures.py       rebuilds every README figure from the result files
tools/grade_sweep.py        the two grade tables: speed and winding temperature up a climb
tools/build_demo.py         generates the static demo page from the result files
tools/make_screenshot.py    re-captures results/demo_screenshot.png from the demo page
tools/parity_check.py       runs the page's own model against the Python one, in node
results/                    fitted parameters, report, figures, GIF
docs/                       hand-drawn diagrams for this README
demo/index.html             the interactive page, no build step
```
