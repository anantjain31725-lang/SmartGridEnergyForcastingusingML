# System architecture

```mermaid
flowchart LR
    R[Local five-minute archive] --> P[Validate and aggregate closed hours]
    P --> A[Hourly archive with gaps]
    A --> T[Train and backtest by forecast origin]
    T --> M[Versioned model and calibration bundle]
    T --> Q[Metrics, coverage and residual reports]
    A --> F[Historical simulation or estimated profile]
    M --> F
    M --> L[Verified live demand forecast]
    S[(SQLite storage)] --> L
    W[Open-Meteo for configured grid] --> L
    F --> D[Streamlit dashboard]
    L --> D
    Q --> D
    D --> S
    S --> E[Forecast-to-actual matching and monitoring]
    E --> D
```

| Responsibility | Module |
|---|---|
| Hourly input contract, raw validation and aggregation | `src/grid_data.py` |
| Past-only features, recursive/direct paths and baselines | `src/grid_features.py` |
| Training, selection, calibration, held-out evaluation and charts | `src/train_v2.py` |
| Mode routing, artifact validation and output metadata | `src/grid_forecast.py` |
| Operational configuration and weather | `src/grid_config.py`, `src/grid_weather.py` |
| Error metrics, residual calibration and drift indicator | `src/grid_reliability.py` |
| Atomic observation and forecast persistence | `src/grid_storage.py` |
| Streamlit pages and exports | `app.py`, `src/grid_dashboard.py` |

Training and requests share the feature functions. A forecast origin is the last closed interval admitted into its demand history. Lead 1 begins at the next interval end. SQLite stores operational timestamps as UTC and uses the configured clock for ingestion. Historical archive timestamps are retained on their original, unverified clock. Streamlit caches the archive, reports and trusted bundle. The dashboard loads only the active page and has no background retraining job.

## V3 serving and storage

```mermaid
flowchart LR
    CSV[Browser observation CSV] --> V[Strict parsing and UTC validation]
    V --> S{Storage configuration}
    S --> P[Temporary private session database]
    S --> O[Protected persistent operator database]
    O --> D[Operator-verified provider]
    A[Hourly archive] --> F[Forecast routing]
    D --> F
    R[Champion registry and integrity checks] --> F
    F --> G[Forecast and grid intelligence]
    F --> U[As-of interval calibration]
    G --> M[Forecast and observation matching]
    U --> M
```

`actuals` stores UTC timestamp, four observations, the optional admitted source, and recording time. `forecast_runs` stores run identity, issue time, mode, point-model version and reliability metadata. `forecast_points` references its run and stores target timestamp, series, lead, prediction and bounds. The v1 schema migration creates source/time indexes without rewriting pre-existing observations.

V1 used row-shifted features and loosely aligned live weather. V2 introduced validated interval-end hourly aggregation, separate modes and transactional storage. V3 adds storage isolation, artifact-to-calibration binding, deployment rollback and advisory analytics without changing the deployed point-model weights.
