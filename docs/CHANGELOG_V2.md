# SmartGrid AI 2.0 changelog

- Rebuilt the hourly archive with interval-end labels and explicit missing observations.
- Added historical simulation, verified demand live mode and an archival weekday/hour estimate.
- Compared direct and recursive forecasting against persistence baselines and a refitted legacy recipe.
- Added per-series and per-horizon calibration, empirical coverage and reliability metadata.
- Added SQLite actuals and forecast history, CSV import/export, and paired error/drift reports.
- Redesigned the Streamlit dashboard with seven workspaces and generated analysis reports.
- Added regression tests, pinned direct dependencies and a GitHub Actions test workflow.

The legacy five-minute prediction entry points and their serialized artifacts remain available for scenario compatibility. V2 reports and deployment instructions apply to the hourly path.
