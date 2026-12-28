# SmartGrid AI 2.0

SmartGrid AI forecasts hourly electricity demand for three zones and an independent total series. The Streamlit dashboard supports historical simulation, current estimates, operator-verified live demand, scenario analysis and forecast error tracking.

The supplied archive ends in December 2024. Its geography, timezone, the physical units of its demand fields and the definitions of its zones are unverified. Forecasts use source units. The dashboard defaults to historical simulation. Live mode requires a verified, compatible source and a complete set of recent observations.

## Run locally

Use Python 3.14 with the checked-in model bundle.

```bash
python -m venv .venv
# Activate the environment, then run:
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m streamlit run app.py
```

The checked-in hourly archive and trained bundle are sufficient for the dashboard. To reproduce the hourly experiment:

```bash
# Optional. Requires the original local input data/df_3_zones_final.csv.
python -m src.grid_data
# The checked-in hourly archive is sufficient for this step.
python -m src.train_v2
```

## Final historical holdout

MAE across all 24 forecast leads in source units. The legacy comparator was refitted and evaluated on the same periods and hours.

| Series | Selected model | Legacy MAE | V2 MAE | Improvement |
|---|---|---:|---:|---:|
| Zone 1 | Recursive HGB | 225.17 | 192.24 | 14.6% |
| Zone 2 | Direct HGB | 194.95 | 188.38 | 3.4% |
| Zone 3 | Direct HGB with origin weather | 154.34 | 132.54 | 14.1% |
| Total | Direct HGB with origin weather | 591.05 | 523.69 | 11.4% |

[Experiment design and results](docs/MODEL_EVALUATION.md) · [Horizon-error chart](reports/v2_horizon_mae.png) · [Metrics CSV](reports/v2_metrics.csv) · [Interval coverage CSV](reports/v2_coverage.csv)

## Documentation

- [Deployment and live configuration](docs/DEPLOYMENT.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Technical audit](docs/TECHNICAL_AUDIT.md)
- [Dataset provenance](docs/DATASET_PROVENANCE.md)
- [Reliability engineering](docs/RELIABILITY_ENGINEERING.md)
- [V2 changelog](docs/CHANGELOG_V2.md)
- [Dashboard walkthrough](DEMO.md)
