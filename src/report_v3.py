"""Generate stratified serving-interval and peak metrics from the frozen archive."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .grid_data import ROOT, TARGETS, load_hourly
from .grid_forecast import load_bundle
from .grid_interval_bank import historical_offsets
from .grid_intervals import interval_statistics
from .grid_reliability import error_metrics
from .grid_features import HORIZONS


def build() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Use only matured historical intervals; set demand cutoffs on fitting data."""
    archive = load_hourly()
    bundle = load_bundle(release="3.0")
    bank = bundle["interval_bank"]
    assessment = ~bank["calibration"]
    origins = pd.DatetimeIndex(bank["origins"][assessment])
    leads = np.arange(1, 25)
    positions = archive.index.get_indexer(origins)[:, None] + leads
    target_clock = archive.index[positions.ravel()]
    seasons = (target_clock.month.to_numpy() % 12 // 3).reshape(positions.shape)
    coverage, peaks = [], []
    for ordinal, target in enumerate(TARGETS):
        observed = archive[target].to_numpy()[positions]
        residuals = bank["errors"][ordinal][assessment]
        points = observed - residuals
        usable = np.isfinite(points) & np.isfinite(observed)
        fit = archive.loc[:bundle["fit_end"], target].dropna()
        median, peak_cutoff = fit.quantile([.5, .9])
        masks = {"all": np.ones(observed.shape, dtype=bool), "below_fit_median": observed < median,
                 "middle_demand": (observed >= median) & (observed < peak_cutoff),
                 "peak_demand": observed >= peak_cutoff}
        masks.update({name: seasons == code for code, name in enumerate(("DJF", "MAM", "JJA", "SON"))})
        complete = usable.all(axis=1)
        if complete.any():
            a, p = observed[complete], points[complete]
            peaks.append({"target": target, "fit_peak_threshold": peak_cutoff,
                          "peak_time_mae_hours": np.abs(a.argmax(axis=1) - p.argmax(axis=1)).mean(),
                          **error_metrics(a.max(axis=1), p.max(axis=1))})
        for level in (80, 90, 95):
            offsets = [historical_offsets(bank, bundle["version"], target, stamp, level) for stamp in origins]
            low, high = np.maximum(0, points + np.asarray(offsets)[:, 0, :]), np.maximum(0, points + np.asarray(offsets)[:, 1, :])
            for segment, mask in masks.items():
                for lead in (0, *HORIZONS):
                    test = mask if lead == 0 else mask & (leads == lead)
                    row = interval_statistics(observed[test & usable], low[test & usable], high[test & usable], level / 100)
                    coverage.append({"target": target, "nominal_pct": level, "segment": segment,
                                     "lead": lead or "all", **row})
    return pd.DataFrame(coverage), pd.DataFrame(peaks)


if __name__ == "__main__":
    coverage, peaks = build()
    coverage.to_csv(ROOT / "reports/v3_interval_regimes.csv", index=False, float_format="%.6f")
    peaks.to_csv(ROOT / "reports/v3_peak_error.csv", index=False, float_format="%.6f")
