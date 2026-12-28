# Deployment

Use Python 3.14 to match the tested Windows environment and CI configuration. Install the direct runtime pins with `python -m pip install -r requirements.txt`, then run `python -m streamlit run app.py`. The checked-in archive and model bundle are loaded on demand. The raw five-minute file and a trained-on-start process are unnecessary for serving.

## Separate public Streamlit deployment

Use the fork `anantjain31725-lang/SmartGridEnergyForcastingusingML`, branch `smartgrid-v2`, entry point `app.py`, standard free tier, and Python **3.14** in Advanced settings. Choose a separate available subdomain for V3. The intended non-secret setting in Advanced settings is:

```toml
SMARTGRID_STORAGE_MODE = "session"
SMARTGRID_MODEL_RELEASE = "3.0"
```

The platform needs an authorized Streamlit login connected to the fork. The session mode allows visitors to upload historical observations and save/view forecast runs in isolated temporary databases. These files may disappear on session expiry, disconnection, restart or redeployment. Export recordings before leaving. Operator-verified live mode is unavailable in a public session. No API key is required for the archive model. [Streamlit Community Cloud deployment documentation](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)

The runtime dependencies exclude LightGBM, which is in the separately installed research requirements. Linux x86-64 uses the CPU-only XGBoost wheel at the same model serialization version. The app loads the compact artifact, residual bank and hourly archive. The raw archive and legacy five-minute artifacts are absent from the runtime container. Community Cloud does not provide an application-controlled durable local SQLite volume through this configuration. [XGBoost installation documentation](https://xgboost.readthedocs.io/en/stable/install.html)

## Configuration

| Environment variable | Value |
|---|---|
| `SMARTGRID_DB_PATH` | SQLite path. Defaults to `data/observed/grid_v2.sqlite3` in the checkout. Use a writable persistent local disk or a dedicated mounted volume with SQLite-compatible locking. |
| `SMARTGRID_READ_ONLY` | Set to `1` for a public deployment to disable observation and forecast writes. |
| `SMARTGRID_STORAGE_MODE` | `session` isolates temporary uploads per browser, `local` uses the configured persistent path, and `readonly` disables writes. The standalone repository defaults to `local`; the Docker image defaults to `session`. |
| `SMARTGRID_MODEL_RELEASE` | `3.0` serves the champion with the bound residual bank. `2.0-compat` restores the original symmetric calibration while keeping the same point artifact. Restart after changing. |
| `SMARTGRID_VERIFIED_SOURCE` | Set only after confirming the observed source has matching grid coverage, units, bounds and interval semantics. Use a non-secret provenance reference. |
| `SMARTGRID_TIMEZONE` | Verified IANA timezone of the operational grid. Required with a verified source. |
| `SMARTGRID_LATITUDE`, `SMARTGRID_LONGITUDE` | Verified grid coordinates for Open-Meteo weather. Required with a verified source. |
| `SMARTGRID_ENABLE_WEATHER_FEATURES` | Optional. Set to `1` for experimental use of current weather covariates where historical selection favored a weather-enabled model. Validate live skill separately. |
| `SMARTGRID_MAX_DEMAND_AGE_MINUTES` | Greater than 0 and at most 60. Default 60. A smaller limit requires users to refresh while the latest closed hour is still recent. |

Configure credentials through the host's secrets store. Persistent `local` mode shares the database across users and requires an access-controlled host. Do not set a purported verified source until the operator has confirmed the matching series, time semantics, geography and units.

### Containers and backups

```bash
docker build -t smartgrid-ai:3 .
docker run --rm -p 8501:8501 smartgrid-ai:3
```

For a protected operator instance mount a SQLite-compatible volume at `/data`, set `SMARTGRID_STORAGE_MODE=local`, and grant the container's UID 10001 write access to the mount. Use one writer deployment on that volume. Use SQLite's backup API or `.backup` for a consistent snapshot while WAL is active. Check the backup with `PRAGMA quick_check`, stop writes before replacing any production database, and preserve the original file during restoration.

The Docker image includes `/_stcore/health` and CI checks its health endpoint and verifies a 24-point forecast inside the container.

### Free alternatives

Hugging Face Docker Spaces can run a Streamlit container and requires a Hugging Face account plus a separate synchronized repository. Free disk is ephemeral. The current Docker image exposes 8501; a Space's Docker README metadata must declare that `app_port`. Render's free services also need account authorization and sleep after inactivity, with ephemeral local storage. Neither option resolves persistence or provides authorized deployment without a hosting account. [Hugging Face Spaces overview](https://huggingface.co/docs/hub/spaces-overview), [Render free service limits](https://render.com/docs/free)

## Observation input

Use one row per local grid hour ending with a timezone offset. Supply four independent nonnegative finite demand readings in units compatible with the model. The column names are kept for dataset compatibility.

```text
Datetime,demand_zone_1_mw,demand_zone_2_mw,demand_zone_3_mw,Power demand
```

An upload accepts up to 10,000 rows and 5 MB. Future timestamps and duplicates within a batch are rejected. Existing timestamp matches are skipped unless explicit replacement is enabled. Only readings attested against the configured source may initialize live forecasting. The dashboard does not supply an automatic utility feed or independently verify the operator's attestation.

The previous project's actuals and forecast CSVs are legacy inputs. Before migration, resolve their timezone, source and required Total readings. The old live forecast CSV has unverified origin alignment and is unsuitable as issued forecast history.
