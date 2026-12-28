# Model evaluation

## V3 serving reliability and promotion decision

The V3 point model retains the V2 champion weights. The 2.1 lead-specific challenger remains research-only because its comparisons reused the same archival series. Promotion requires an independently sourced prospective test with verified timestamps and units, a pre-registered paired MAE comparison by target and lead, and acceptable peak, subgroup, calibration, resource and operational fallback results. Release `2.0-compat` rolls back interval behavior without changing point weights. The historical interval bank is linked to the exact serialized champion checksum.

On the original holdout, Total's V3 serving nominal 90% intervals covered **81.75%** of 4,308 matched forecasts. Coverage was **73.90%** on 1,636 peak-demand points and **92.49%** on 1,904 middle-demand points. Fit-period demand quantiles define these regimes. Coverage was 72.96% in DJF, 78.57% in MAM, 77.72% in JJA and 87.95% in SON on this holdout. These comparisons are retrospective and reveal undercoverage during peak and low-demand hours. The threshold monitor displays bounds as model uncertainty, with no exceedance probability.

Among the 23 complete Total assessment windows, daily horizon peak magnitude MAE was **831.84 source units** and mean absolute peak-time displacement was **5.13 hours**. The small complete-window count follows from filtering on all 24 observed outcomes. [Season and demand regime metrics](../reports/v3_interval_regimes.csv) · [Peak metrics](../reports/v3_peak_error.csv)

## V2.1 retrospective nested validation

Three disjoint assessment blocks end on 15 January, 22 June and 12 December 2024. Each fold rebuilds training, inner model-selection and inner calibration periods before its assessment. The original V2 holdout was already examined, so these are chronological retrospective estimates on the same archive. Prospective skill remains unmeasured. See [fold timestamps and decisions](../reports/v21_validation.json).

The comparison reproduces the V2 selection recipe inside each fold and evaluates the V2.1 policy on the same points. The V2.1 pool adds compact HGB, ElasticNet, LightGBM, two bounded XGBoost settings, a validation-weighted top-three ensemble, lead-specific selection and a shrunk lead-specific residual bias correction. It reverts to the V2 winner unless its selected candidate reduces inner validation MAE by over 1.5%. A separate fixed-fit comparator freezes the first fit prefix and repeats model selection over each fold's respective validation period.

| Series | Fixed fit | V2 recipe | V2.1 policy |
|---|---:|---:|---:|
| Zone 1 | 179.45 | 167.54 | 157.05 |
| Zone 2 | 159.18 | 149.23 | 142.19 |
| Zone 3 | 114.80 | 108.32 | 104.16 |
| Total | 438.46 | 413.03 | 393.97 |

Lead-specific selection won inner validation in every fold and series. For Total, tuned deeper XGBoost scored 405.84, the ensemble 406.83, residual correction 412.48, LightGBM 416.19 and ElasticNet 494.65. For Zone 3, the ensemble, residual correction and deeper XGBoost were close at 106.85–106.93. No candidate's retrospective score is used as a live performance claim. Serving retains the smaller V2 point bundle pending a prospective model comparison.

The point CSV includes all seasons, weekdays, weekends and high-demand points. Peak-demand points are defined against the respective series' 90th fit-period percentile. The profile replay uses all eligible origins, including those with missing origin demand. Comparisons between profiles use common valid outcomes and report availability separately.

| Minimum unavailable history (days) | V2 seasonal | Calendar median | Multi-year weighted | Trend adjusted |
|---:|---:|---:|---:|---:|
| 7 | 958.96 | 877.41 | 881.46 | 873.43 |
| 30 | 958.96 | 898.15 | 902.64 | 948.79 |
| 90 | 958.96 | 907.35 | 904.21 | 904.30 |
| 180 | 958.96 | 907.35 | 904.21 | 921.34 |
| 365 | 896.29 | 929.61 | 931.28 | 1,028.74 |
| 730 | 1,208.19 | 1,060.79 | 1,033.29 | 984.40 |

These Total MAEs describe different available cases at each age. The 730-day comparison excludes hours without enough antecedent history. Serving uses calendar median for short gaps, the seasonal median near a year and the weighted profile for other ages. Trend adjustment can help at long ages but worsens the 30- and 365-day comparisons, so it remains an experiment. Weather-conditioned demand estimation was withheld since the zones and weather station could not be verified.

### Intervals

The interval method is selected by mean interval score across the 80%, 90% and 95% levels on the latter half of the inner calibration period. The earlier half seeds the method, and calibration is separate from the outer assessment. Rolling and adaptive methods receive only residuals from completed earlier forecast windows. The seasonal method backs off to pooled calibration if its season has fewer than 40 observations at a lead. Interval score is width plus `2 / alpha` times distance outside the interval.

| Total, nominal 90% | Coverage | Mean width | Interval score |
|---|---:|---:|---:|
| V2 recipe and symmetric bands | 89.57% | 1,970.31 | 2,872.88 |
| V2.1, symmetric | 89.98% | 1,909.98 | 2,782.05 |
| V2.1, asymmetric | 89.99% | 1,887.24 | 2,753.89 |
| V2.1, rolling | 90.19% | 1,935.67 | 2,797.33 |
| V2.1, seasonal | 90.23% | 1,924.38 | 2,787.00 |
| V2.1, adaptive | 89.64% | 1,868.62 | 2,772.28 |
| V2.1, inner-selected method | 90.39% | 1,955.93 | 2,766.08 |

For the **shipped V2 point bundle**, a separate replay uses the same origin eligibility for the former and new bands on the original holdout. Total's 90% coverage at leads 1, 6, 12 and 24 changed from 83.52%, 85.31%, 74.72%, 82.63% to 84.07%, 84.18%, 78.65%, 83.16%. Its interval score improved at all four leads while coverage fell at lead 6. Coverage remains below nominal. Alternative methods on that holdout are in the CSV and were not used to tune the serving method.

[Point and segment metrics](../reports/v21_point.csv) · [All 24 leads, levels, counts and widths](../reports/v21_intervals.csv) · [Serving interval comparison](../reports/v21_serving_intervals.csv) · [Estimated profile metrics](../reports/v21_profiles.csv) · [Validation figure](../reports/v21_validation.png)

### Explanations and runtime

Exact grouped Shapley values compare the shipped forecast against training-median inputs. On sampled holdout origins, mean absolute Total effects across leads were 1,337.90 for demand lags and rolling means, 232.85 for calendar and lead, and 56.03 for weather. Group magnitudes describe model dependence, including recursive feedback, and do not establish causation. [Global grouped effects by lead](../reports/v21_explainability.csv)

The nested experiment took 391.49 seconds under Windows and Python 3.14. Across 15 requests per mode, median historical and estimated inference took 214.28 ms and 29.43 ms, respectively. Peak working set was 197 MiB for the standalone benchmark. The point artifact is 1,926,297 bytes, with a 262,274-byte residual bank. These figures exclude the Streamlit server, network and concurrent traffic. [Per-fit timings](../reports/v21_training.csv) · [Serving benchmark](../reports/v21_runtime.json)

## Protocol

The raw archive was available locally. This experiment retrained hourly models on a rebuilt archive with 34,561 hourly bins. It did not retrain the legacy five-minute artifacts.

| Partition | Last timestamp on the archive clock | Purpose |
|---|---|---|
| Fit (55%) | 2023-03-05 00:00 | Fit models and feature preprocessing |
| Selection (15%) | 2023-10-07 00:00 | Choose the lowest pooled 24-lead MAE per target |
| Calibration (15%) | 2024-05-10 00:00 | Fit uncertainty radii for retained methods |
| Test (15%) | 2024-12-12 01:00 | Evaluate frozen model choices and intervals |

Each evaluation period had 207 candidate origins, spaced every 25 hours to rotate clock hours without overlapping target windows. Series require an observed origin reading for the demand-conditioned comparison. Missing outcome readings are excluded pairwise. Each selected model and its legacy and previous-day comparators scored 4,308 forecast points per target. Peak metrics only use complete 24-hour actual/predicted pairs.

The direct model pools forecast leads into one model per target with lead as a feature. Each direct prediction uses the same origin history and its own target calendar and seasonal anchors. Recursive models fit lead 1 and feed predicted values back for later leads. Training labels stay within the fit partition. Direct origins are subsampled every five hours for each lead to bound runtime.

Ridge, HistGradientBoosting, Random Forest and XGBoost were evaluated as direct and recursive models. Previous hour, previous day and previous week persistence are reference methods. Missing day or week values fall back to previous-hour persistence. The seasonal estimate is evaluated against the same dates using a profile from 52 weeks earlier and does not use demand from the evaluation origin. Its sample counts and MAE are reported separately. LightGBM and deep learning were not run.

The earlier hourly HGB feature recipe was refitted on the same fit period. Its one-hour selection procedure compared HGB, previous hour and previous day on the selection origins. In rolling inference, both legacy and V2 weather-enabled forecasts use weather from the origin and never use realized weather after it.

## Results

| Series | Legacy MAE | V2 MAE | Previous-day MAE | V2 RMSE | V2 R² |
|---|---:|---:|---:|---:|---:|
| Zone 1 | 225.17 | 192.24 | 304.65 | 289.64 | .8452 |
| Zone 2 | 194.95 | 188.38 | 200.60 | 252.47 | .7704 |
| Zone 3 | 154.34 | 132.54 | 150.93 | 183.76 | .8632 |
| Total | 591.05 | 523.69 | 544.83 | 726.02 | .7103 |

The weather ablation compares HGB pairs with identical strategies and origin clocks. For direct HGB, adding origin weather improved final MAE for Zone 1 by 0.19 and Zone 3 by 2.61, while worsening Zone 2 by 1.80 and Total by 6.28. All four recursive weather variants worsened final MAE versus their weather-free counterparts. Zone 3 and Total were selected with weather by the earlier validation partition. These results describe origin-persistence inputs and offer no measured live-weather skill.

Total estimated-profile MAE was 1,135.05 on 4,284 scored points. The estimated mode trades accuracy for availability. That evaluation uses one-year transfer. Current forecasts can reach farther back and their real-time accuracy is unknown.

MAE averages absolute forecast-minus-actual errors. RMSE takes the square root of mean squared error. R² compares squared errors with a mean-demand reference. MAPE excludes zero actuals, and WAPE divides absolute error by summed absolute actuals. Bias keeps the sign of forecast minus actual. The peak row additionally measures absolute peak-time displacement in hours.

[All metrics, including 1, 6, 12 and 24 hours, peak metrics and baselines](../reports/v2_metrics.csv) · [Horizon comparison plots](../reports/v2_horizon_mae.png) · [Holdout residuals](../reports/v2_residuals.csv.gz) · [Fit timings](../reports/v2_training.csv)

## Runtime and verification

The recorded run took 93.83 seconds from loading the archive through writing reports on local Windows hardware under Python 3.14. The shipped bundle is 1,926,297 bytes. Loading the archive and bundle took 0.88 seconds in a separate process. Over 15 consecutive historical runs, median point-and-interval latency was 238 ms and maximum was 334 ms. The inference process peaked at about 195 MiB of working set, including imported libraries. These measurements exclude Streamlit server overhead, concurrent users, and network calls.

The local suite passed 21 tests, including the 12 baseline tests. Streamlit's HTTP health endpoint returned `200 OK` and the in-process dashboard smoke test opened all seven workspaces and generated an estimated forecast. Live and weather failure tests use mocked responses.

## Research extensions

Obtain station provenance and issue-time weather reforecasts, repeat the ablation across several withheld seasons, then test horizon-specific calibration conditional on weather regimes. Compare expanding-window retraining against the fixed-fit origin protocol and verify zone accounting before testing any reconciliation. Numerical feature attributions were not generated for this release.
