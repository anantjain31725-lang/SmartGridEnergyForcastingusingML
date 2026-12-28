# Reliability engineering

## V2.1 operational behavior

The current-demand freshness setting is configurable from greater than zero through 60 minutes. A complete latest-hour reading and the configured maximum age are both required. Fixed UTC-phase validation prevents silently shifting sources with fractional daylight-saving clock changes. SQLite reads return only the configured source's observations already recorded by the request cutoff. The verified CSV workflow supports manual submission and upload with operator attestation. No external utility API has a verified mapping to all four trained series.

Weather responses are validated before caching. The cache is bounded to 32 coordinate/horizon keys and holds successful responses for five minutes. An HTTP 502, 503 or 504, timeout or connection error permits one retry. Faults and invalid values still route live demand to the explicit fallback. Retrieval time is exposed separately from forecast generation time.

For historical ML forecasts, the shipped interval bank uses methods selected before the original V2 holdout. The selected bank method is seasonal for Zone 1 and asymmetric for Zones 2–3 and Total. A rolling or adaptive research replay receives only earlier matured outcomes. Legacy fallback forecasts still use the existing calibrated symmetric radii where available. Live and estimated modes have no verified interval coverage, so bounds remain unavailable there.

Repeated saves of an identical run are idempotent. SQLite wraps the run and its points in one transaction and uses WAL for local concurrency. Drift comparisons balance six-hour lead buckets, using only buckets with at least six observations in each of two consecutive 48-reading windows.

## Modes and freshness

- **Historical simulation** uses only readings through the selected origin and holds the origin-hour weather constant if available. Early origins use previous-week persistence until model selection is complete. Calibrated bands become available once calibration has ended.
- **Live demand forecasting** requires deployment configuration and all four verified demand readings for the latest closed grid hour. A stale or missing origin switches to estimated mode with a warning. The weather request uses verified coordinates, UTC times and the 24 forecast timestamps. A failed or invalid response selects a demand persistence fallback. Open-Meteo values are shown when available. Live forecasts default to weather-free models. An experimental opt-in uses per-lead Open-Meteo forecasts for targets whose historical winner used weather. [Open-Meteo API reference](https://open-meteo.com/en/docs)
- **Estimated demand forecasting** uses calendar-median, previous-year seasonal or recency-weighted historical profiles, depending on available demand age. Profiles share weekday and hour keys and use observations through the available cutoff. Sparse hours remain unavailable. Live and estimated interval bands are withheld until deployment-specific calibration is supported.

Input timestamps retain missing hours. Demand checks surface gaps, extreme training-range departures, and a large jump from the recent median using a median absolute deviation rule. Scenario weather receives physical-range and training-range checks.

## Interval method and actual coverage

For each method, series and lead, sort the absolute residuals from the calibration period. At nominal coverage `p` with `n` usable residuals, choose order statistic `ceil((n+1) × p)`. Add and subtract the selected radius from the point forecast and clip the lower endpoint at zero. At least 20 valid residuals and a finite order statistic are required. Temporal dependence and distribution shift limit conformal guarantees. Historical coverage is reported separately from nominal levels.

For selected Total forecasts, the nominal 90% intervals covered 83.5%, 85.3%, 74.7% and 82.6% on the final holdout at leads 1, 6, 12 and 24. The nominal 95% intervals covered about 89–90% at those leads. Undercoverage is a measured limitation. [Coverage by method, series and hour](../reports/v2_coverage.csv)

## Monitoring

Each issued run records generation time, data cutoff, mode, age basis, method, model version, weather source, horizon, uncertainty, fallback and warnings. SQLite matches current forecasts issued before the outcome timestamp to observations. The latest issued forecast is selected per target timestamp, mode and version. Live matches require the same verified source. The monitoring table reports errors and observed coverage where bounds exist. After 96 matches per series, mode and version it compares the most recent 48 absolute errors with the preceding 48. A recent MAE above 1.5 times the earlier window surfaces a drift alert. This threshold is an operational indicator calibrated neither for hypothesis testing nor automatic retraining.
