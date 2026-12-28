# Deployment

Use Python 3.14 to match the tested Windows environment and CI configuration. Install the direct runtime pins with `python -m pip install -r requirements.txt`, then run `python -m streamlit run app.py`. The checked-in archive and model bundle are loaded on demand. The raw five-minute file and a trained-on-start process are unnecessary for serving.

On Streamlit Community Cloud, choose Python 3.14 in Advanced settings, set the entry point to `app.py`, and deploy with `SMARTGRID_READ_ONLY=1` for a public demo. Linux CI exercises the pinned environment and the dashboard; cloud deployment itself was not performed. The research dependencies are isolated in `requirements-research.txt` so the service does not install LightGBM. [Streamlit Community Cloud deployment documentation](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)

## Configuration

| Environment variable | Value |
|---|---|
| `SMARTGRID_DB_PATH` | SQLite path. Defaults to `data/observed/grid_v2.sqlite3` in the checkout. Use a writable persistent local disk or a dedicated mounted volume with SQLite-compatible locking. |
| `SMARTGRID_READ_ONLY` | Set to `1` for a public deployment to disable observation and forecast writes. |
| `SMARTGRID_VERIFIED_SOURCE` | Set only after confirming the observed source has matching grid coverage, units, bounds and interval semantics. Use a non-secret provenance reference. |
| `SMARTGRID_TIMEZONE` | Verified IANA timezone of the operational grid. Required with a verified source. |
| `SMARTGRID_LATITUDE`, `SMARTGRID_LONGITUDE` | Verified grid coordinates for Open-Meteo weather. Required with a verified source. |
| `SMARTGRID_ENABLE_WEATHER_FEATURES` | Optional. Set to `1` for experimental use of current weather covariates where historical selection favored a weather-enabled model. Validate live skill separately. |
| `SMARTGRID_MAX_DEMAND_AGE_MINUTES` | Greater than 0 and at most 60. Default 60. A smaller limit requires users to refresh while the latest closed hour is still recent. |

Configure environment values through the host or service manager. Keep service credentials outside the checkout. The SQLite path is shared across browser sessions for the same process. Use an access-controlled host for writes and back up the database with a SQLite-compatible backup operation. On an ephemeral hosted instance, saved observations and forecast history can disappear after a restart. Community Cloud persistence and resource limits were not tested. For a public historical demonstration without a persistent volume, deploy `app.py` with read-only storage.

## Observation input

Use one row per local grid hour ending with a timezone offset. Supply four independent nonnegative finite demand readings in units compatible with the model. The column names are kept for dataset compatibility.

```text
Datetime,demand_zone_1_mw,demand_zone_2_mw,demand_zone_3_mw,Power demand
```

An upload accepts up to 10,000 rows and 5 MB. Future timestamps and duplicates within a batch are rejected. Existing timestamp matches are skipped unless explicit replacement is enabled. Only readings attested against the configured source may initialize live forecasting. The dashboard does not supply an automatic utility feed or independently verify the operator's attestation.

The previous project's actuals and forecast CSVs are legacy inputs. Before migration, resolve their timezone, source and required Total readings. The old live forecast CSV has unverified origin alignment and is unsuitable as issued forecast history.
