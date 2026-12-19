# drivelab fit report

Measured side only. Every number below comes from the FPV-DB bench rows; the vehicle predictions are a separate, unvalidated simulation.

Dataset: FPV-DB open dataset, generated 2026-12-19, 200 motors, licence CC BY 4.0 - attribution: link https://fpv-db.com, sha256 94cbc12ccd62ba48752ac1bcc58d6fb2e7ef8b0189c2dee642c1ac375a8e5049.

Validation: for each motor the model is fitted on every propeller but one, then scored on the held-out propeller. No row is used for both.

- groups scored: 51
- median held-out speed error: 10.8%
- 90th percentile speed error: 33.0%
- best / worst: 0.6% / 184.9%
- median current error: 12.54 A
- median fitted Kv / labelled Kv: 0.92

Groups considered: 76. Scored: 51. Skipped for too few usable rows: 135, too few propellers: 5, too few test rows: 0, no identifiable fit: 9, non-physical fit: 0.

Labelled Kv disagrees with the bench fit by more than 40% in 7 of 51 groups (median fitted/labelled ratio 0.92). Those fits are kept: the label is marketing copy, the bench row is the measurement.

Residuals of the measured rows against the fitted plane (V_batt*duty - R*I - Ke*w - V0): median 2064 mV over all groups, 734 mV for the 25 groups under 10% held-out error and 3707 mV for the 8 groups over 30%. A group whose rows scatter off that plane cannot be fitted better by any R and Ke, which is what the worst rows in the table are.

Can R and Ke be separated at all? The two regressors are the measured current and the speed, and they rise together with throttle, so the split rests on the part of the spread that is not proportional. Over the scored groups the two are correlated at a median of 0.914 and the scaled design matrix has a median condition number of 5.3, which is not the problem: the error does not track it. What it does track is how widely the pooled battery voltages differ. The 8 groups whose rows were all measured at one voltage have a median held-out error of 2.6%; the 43 that pool several voltages have 15.5%, and the rank correlation between error and the voltage ratio v_max/v_min is 0.48. Pooling rows taken at different battery voltages is where this model stops being one model, which is the same thing the residuals say from the other side.

Held-out rows split by whether they sit inside the range the model was fitted on (current and speed both): 628 rows inside, pooled median speed error 9.5%; 126 rows outside, pooled median 15.3%. A held-out propeller is not automatically an extrapolation, and the median of the per-group medians is 10.4% and 12.6%.

### The worst rows, and what makes them worst

| motor | speed err | propellers in fit | battery voltages in fit | cond(R, Ke) | Ke spread across propellers |
|---|---|---|---|---|---|
| BrotherHobby VY 1507 | 184.9% | 2 | 4 | 5.73 | 3.02x |
| T-Motor Velox V2207 V3.0 2207 | 70.2% | 6 | 21 | 4.92 | 1.99x |
| BrotherHobby VS 2207 | 59.4% | 2 | 6 | 5.76 | 1.85x |

The last column is the back-EMF constant each propeller's own rows imply, as the ratio of the largest to the smallest. One motor measured honestly gives the same Ke from every propeller; a ratio well above 1 says the rows disagree about the machine they came from, and no single R and Ke can satisfy all of them. It tracks the error: across the 51 groups with more than one propeller the rank correlation between that ratio and the held-out error is 0.71, the 14 groups above 1.5x have a median error of 30.6% and the 37 at or below it have 6.8%.

None of the 8 groups above 30% was fitted from a single battery voltage, and their conditioning is ordinary, so the collinear-group explanation does not account for the worst rows on this dataset. The Ke spread does: the worst group's propellers imply constants 3x apart, which is not a machine any two parameters describe, and the error falls away as the spread closes. What the dataset cannot say is why those rows disagree - a mislabelled propeller, a hot winding, a different unit - because the bench notes are not in it. The rows are inconsistent; the reason is still the dataset's to answer.

| motor | kv label | R (mOhm) | Ke (V s/rad) | fitted Kv | speed err | current err | resid (mV) | rows train/test |
|---|---|---|---|---|---|---|---|---|
| T-Motor IT'S 2306.5 | 1750 | 160.3 | 0.00584 | 1636 | 0.6% | 0.48 A | 108 | 30/10 |
| T-Motor IT'S 2208 | 1750 | 147.9 | 0.00563 | 1696 | 0.7% | 0.32 A | 110 | 30/10 |
| VCI HOBBY 2207 LT - (Fire) | 2160 | 172.4 | 0.00416 | 2295 | 0.9% | 0.47 A | 451 | 16/8 |
| VCI HOBBY Yuki Savage 2207 | 2120 | 133.9 | 0.00414 | 2308 | 1.1% | 0.72 A | 253 | 16/16 |
| T-Motor F1203 | 7000 | 512.2 | 0.00167 | 5715 | 1.6% | 0.12 A | 349 | 55/11 |
| CNHL SpeedyPizza AxisFlying Diavola 2207 | 1960 | 54.8 | 0.00903 | 1057 | 1.6% | 6.92 A | 463 | 8/8 |
| VCI HOBBY Spark 2208 | 1850 | 150.6 | 0.00552 | 1731 | 1.8% | 1.34 A | 2264 | 32/8 |
| VCI HOBBY VCI Spark 2207 Pro | 1950 | 43.6 | 0.00628 | 1521 | 2.2% | 8.55 A | 756 | 72/24 |
| Axisflying AF2207.5 | 1860 | 99.5 | 0.00774 | 1233 | 2.3% | 4.67 A | 558 | 48/8 |
| T-Motor F60 2207.5 Pro V-LV | 2020 | 107.9 | 0.00701 | 1362 | 2.7% | 4.44 A | 584 | 30/10 |
| Axisflying AE V2 2306.5 | 1860 | 41.1 | 0.00684 | 1397 | 3.0% | 10.97 A | 561 | 16/16 |
| Axisflying AE 2207 | 1850 | 81.1 | 0.00670 | 1425 | 3.1% | 7.00 A | 734 | 16/16 |
| T-Motor F90 2806.5 | 1300 | 190.9 | 0.00696 | 1372 | 40.5% | 32.70 A | 4313 | 55/22 |
| T-Motor Velox V2306 V3.0 2306 | 1500 | 300.3 | 0.00387 | 2467 | 47.6% | 9.87 A | 2924 | 74/10 |
| BrotherHobby VS 2207 | 2400 | 129.8 | 0.00375 | 2546 | 59.4% | 40.11 A | 3216 | 16/8 |
| T-Motor Velox V2207 V3.0 2207 | 1500 | 220.8 | 0.00437 | 2184 | 70.2% | 20.12 A | 3477 | 89/10 |
| BrotherHobby VY 1507 | 4150 | 300.4 | 0.00290 | 3292 | 184.9% | 29.91 A | 5548 | 24/8 |

Full per-motor results: `results/fit_results.json`.

Reading the table: the fit is a lumped two-parameter model (R, Ke) plus an optional fixed ESC drop. Speed is predicted well for most motors; current is worse because at low current the resistance term dominates and ESC losses are not modelled.

Honest limits: single operating family (propeller load, not a wheel), no temperature dependence, no ESC switching losses, no battery sag, no motor-to-motor production spread. A held-out propeller is a harder test than a random row split, which is why the errors look larger than the usual datasheet agreement.
