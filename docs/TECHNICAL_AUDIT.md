# Technical audit

## V3 release review

| Severity | Evidence and impact | Resolution |
|---|---|---|
| High | The former serving model check covered serialized weights but did not bind the residual bank to the exact model file. | Verify the point checksum before loading and require the residual bank's checksum identifier to match. Provide rollback to the original symmetric bands. |
| High | Local SQLite stores were shared across browser sessions, and attaching them to a public app would expose user-entered observations. | Add an explicit temporary per-session mode, a read-only mode and a separate access-controlled persistent mode. Never admit a verified live provider in public session mode. |
| Medium | Observation uploads accepted parser-normalized headers. | Validate text encoding, headers, row shape, size and count before SQLite. Ignore provenance assertions supplied inside a file. |
| Medium | The database had no schema version and no source/recording-time index. | Transactionally migrate pre-existing files, create indexes and refuse unexpected newer schemas. |
| Medium | Peak-time error and interval behavior under demand extremes were not separately reported for the served bundle. | Publish complete-window peak metrics and stratified 80%, 90% and 95% results. Surface observed undercoverage. |
| Medium | The dashboard had no advisory threshold, ramp or configurable demand condition workspace. | Add Grid Intelligence and demand sensitivity without treating source units as asset ratings. |
| Medium | Dependency audit reported one Pillow advisory without an installable fixed package at the time. | Restrict uploads to text, use repository-owned report images, and document the residual finding. |

## V2.1 follow-up to `d9040a7`

| Finding | Resolution |
|---|---|
| `asfreq("h")` silently dropped measurements across two UTC-hour phases, possible when a timezone changes its offset by 30 minutes. | Validate uniform UTC phase before reindexing. An incompatible verified input triggers estimated mode and a warning. |
| Run identity was generated on every save, allowing duplicates and a moving comparison tie-break. | Deterministic run identity and atomic insert under concurrent retries. Initialize SQLite schema once per process/path startup when needed. |
| Verified observations had timestamps but no read-time filter in the provider path. A UI session could also retain an older current run after its hour changed. | Source-scoped provider filters recorded time and observation time. Current dashboard runs key on the closed hour, verified configuration and freshness state. Uploads invalidate the UI forecast cache. |
| The weather service was called on every refresh, without a transient retry or cached retrieval timestamp. | Validate response shape, retry selected transient failures once, and cache successful responses for five minutes. Report retrieval age source metadata. |
| Serialized model compatibility was checked only after loading the bytes. | Verify the shipped SHA-256 checksum from the open file before joblib loads it, then enforce model schema and versions. |
| Drift errors pooled different mixes of forecast leads. | Compare the same sufficiently represented six-hour lead groups in successive observation windows. |
| Reusing the V2 test to choose new models or interval widths would taint the comparison. | Use nested chronological assessment, and report shipped-model interval results on the earlier holdout separately. |
| The previous archive included a single lagged estimate with no age sensitivity comparison. | Replay four profile methods across six age conditions on comparable cases. Serve a profile appropriate to age and keep estimated mode distinct. |

The current five-minute legacy API remains experimental. Its weather perturbations and V2 archival benchmark are excluded from live-feed validation.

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
