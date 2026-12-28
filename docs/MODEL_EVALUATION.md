# Model evaluation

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
