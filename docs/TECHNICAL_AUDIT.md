# Technical audit

Baseline `be72f57` on the fork's `smartgrid-v2` branch. All 12 existing tests passed before changes. The baseline shipped a five-minute model suite, a separate hourly artifact, processed inputs, reports and a Streamlit dashboard. The original five-minute input was available locally and omitted from Git because of its size.

| Severity | Finding and evidence | V2 resolution |
|---|---|---|
| Critical | `morocco_hourly.py` selected weather after the current API time while initializing demand lags from the archive ending in 2024. The old fetcher defaulted to Delhi. | Historical, verified live and estimated modes have separate initialization and timestamps. Weather coordinates require operator-supplied provenance. |
| High | The legacy hourly preprocessor time-interpolated empty bins and backfilled edges. Left-labeled bins exposed a full hour before its readings had arrived. | Rebuilt from raw readings. An hour is usable once twelve distinct five-minute readings close. Missing or partial hours stay missing. |
| High | Five-minute preprocessing shifted row positions across gaps. Legacy inference could reuse pre-shifted columns from the last row, and hourly inference removed null readings before indexing lags. | V2 uses explicit hour-aligned windows. The preserved five-minute scenario API rebuilds its reference lags on a five-minute grid. The legacy hourly path rejects misalignment. |
| High | The legacy hourly trainer chose models from one-step MAE with realized lags, then refit on the full archive. The archived weights were ineligible for a clean comparison on overlapping holdout dates. | Fixed fit, selection, calibration and test periods. Refitted the legacy recipe on the V2 fit partition for comparison. |
| High | `add_empirical_bands` multiplied zone predictions by 0.94 and 1.06. No residual calibration supported those values. | Calibrate by method, series and lead. Publish 80%, 90% and 95% observed coverage. Legacy bounds return missing values. |
| High | README and reports promoted MW and named possible Delhi distribution areas without a primary source record. Earlier Git history describes a different Morocco dataset. | Use source units, neutral zones and independent total, and record the provenance gap. |
| Medium | Legacy accuracy figures mixed five-minute one-step evaluation with hourly forecasts. Some listed winners had worse MAE than alternative models in the same table. | Dashboard scores come from generated V2 tables. Selection uses pooled 24-lead validation MAE. |
| Medium | Forecast/actual CSV writes were read-modify-write operations and used inconsistent timestamp and target schemas. | Transactional SQLite, explicit offsets and local hour boundaries, duplicate policy, and pre-target forecast matching. |
| Medium | Weather failures filled absent fields with constants and dropped invalid rows, allowing timestamps to shift. | Validate hourly timestamps and ranges. Weather failure routes verified demand to an explicit baseline. |
| Medium | Loose package minimums left artifact compatibility unspecified. Model loading used joblib. | Pin tested direct dependencies and check bundle schema and serializer versions. Load shipped, trusted joblib artifacts only. |
| Medium | Tracking data included historical results labeled live. | Preserve previous CSV and plots as legacy evidence and exclude them from V2 operational monitoring. |

Archive provenance and operating-feed compatibility remain unresolved. See [dataset provenance](DATASET_PROVENANCE.md) and [deployment](DEPLOYMENT.md).
