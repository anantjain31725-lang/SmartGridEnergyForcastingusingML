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
