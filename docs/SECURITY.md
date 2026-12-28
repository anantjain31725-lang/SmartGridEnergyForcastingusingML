# Security review

| Surface | Release controls |
|---|---|
| Credentials | Cloud credentials stay in the host's secret store. SQLite paths and model configuration are deployment settings. The app logs error types without credentials or uploaded rows. |
| CSV upload | UTF-8 comma-separated text, 5 MB and 10,000 rows maximum, unique headers, equal field counts, explicit timestamp offsets, and finite nonnegative values. Content in an uploaded provenance field does not confer verified status. |
| SQL and concurrency | Input values use SQLite parameters. Transactional batches, identity keys, WAL and versioned schema migration prevent partial writes and duplicate forecasts. |
| Public storage | Session mode uses a separate temporary database for each Streamlit session, caps database pages and does not admit the configured live provider. Protected local storage can persist on an explicit volume. |
| Model loading | Only a known release is selectable. The model file is hashed before trusted joblib deserialization, validated for supported serializer versions, and matched to the residual bank's point-artifact SHA-256. Keep the repository and checksum under access controls. |
| Network | Open-Meteo requests use a fixed HTTPS endpoint, bounded timeouts, at most one selected transient retry and a small validated response cache. Public profile forecasts use archived data. |
| Resource limits | Validate uploads before writing, limit SQLite pages for the session sandbox, cache shared read-only artifacts, and render only the active workspace. |

Serve persistent operator mode behind access control. Session isolation is scoped to one Streamlit backend session, and its lifespan depends on host cleanup. Avoid uploading sensitive utility records to a public demonstration. See the deployment guide for recovery and model rollback.

The dependency audit of the installed release environment reported one vulnerability in Pillow 13.0.0, CVE-2026-137940. The advisory lists 13.1.0 as the fixed release. The package index offered 13.0.0 as its latest installable version during verification. User uploads are text CSVs, and the image displays use only trusted reports checked into the repository. This limits exposure in the application workflow and leaves the dependency finding open until a fixed package is available. [Pillow security advisory](https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9)
