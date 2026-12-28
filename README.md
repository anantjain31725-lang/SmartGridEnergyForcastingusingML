# SmartGrid AI 3.0

**Intelligent Electricity Demand Forecasting, Reliability Monitoring and Grid Decision Support System**

SmartGrid AI forecasts hourly electricity demand for three zones and an independent total series. The Streamlit dashboard supports historical simulation, current estimates, operator-verified live demand, scenario analysis, grid threshold and ramp monitoring, and forecast error tracking.

The supplied archive ends in December 2024. A public Delhi research export matches all 3,000 compared total-demand observations. The exact collection source, timezone, physical units and three zone definitions remain unverified. Forecasts use source units. The dashboard defaults to historical simulation. Live mode requires compatible, verified observations. The public deployment configuration uses temporary storage isolated to each browser session.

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

To reproduce the V2.1 research reports:

```bash
python -m pip install -r requirements-research.txt
python -m src.validate_v21
python -m src.grid_interval_bank
python -m src.grid_explain
python -m src.report_v21
python -m src.report_v3
```

## V2.1 nested chronological validation

Pooled 24-lead MAE in source units on common evaluation origins. The V2 recipe is refit and reselected within each fold. The V2.1 policy selects across candidate models by lead. This experiment evaluates the policy across three retrospective assessment blocks. The dashboard continues to serve the compact V2 point bundle, with V2.1 interval calibration and estimated-demand profiles.

| Series | V2 recipe | V2.1 point policy |
|---|---:|---:|
| Zone 1 | 167.54 | 157.05 |
| Zone 2 | 149.23 | 142.19 |
| Zone 3 | 108.32 | 104.16 |
| Total | 413.03 | 393.97 |

For Total, the nested nominal 90% interval policy achieved 90.39% pooled coverage, compared with 89.57% for the refitted V2 recipe. Per-lead results and the separate serving bundle comparison are available in the [evaluation](docs/MODEL_EVALUATION.md).

## Original V2 historical holdout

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
- [Browser user manual](docs/USER_MANUAL.md)
- [Grid decision support](docs/GRID_INTELLIGENCE.md)
- [Security review](docs/SECURITY.md)
- [Research paper draft](docs/RESEARCH_PAPER.md)
- [V3 release report](docs/FINAL_PROJECT_REPORT.md)
