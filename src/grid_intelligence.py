"""Forecast decision support on aligned hours and explicitly supplied thresholds."""
from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np
import pandas as pd

from .grid_data import HOUR


@dataclass(frozen=True)
class GridAssessment:
    timeline: pd.DataFrame
    peak: float | None
    peak_at: pd.Timestamp | None
    max_rise: float | None
    max_fall: float | None
    first_exceedance: pd.Timestamp | None
    exceedance_hours: int | None
    uncertain_hours: int | None


def assess(points: pd.DataFrame, target: str, *, threshold: float | None = None,
           ramp_limit: float | None = None) -> GridAssessment:
    """Measure peaks, hourly ramps and threshold exposure without bridging gaps."""
    for name, value in (("Threshold", threshold), ("Ramp alert level", ramp_limit)):
        if value is not None and (not math.isfinite(value) or value <= 0):
            raise ValueError(f"{name} must be finite and greater than zero.")
    index = points.index
    if not isinstance(index, pd.DatetimeIndex) or index.hasnans or index.has_duplicates or not index.is_monotonic_increasing:
        raise ValueError("Grid assessment requires unique, ordered forecast timestamps.")
    data = points[[target, f"{target}_lower", f"{target}_upper"]].copy()
    data.columns = ["Demand", "Lower", "Upper"]
    data = data.where(np.isfinite(data))
    consecutive = data.index.to_series().diff().eq(HOUR)
    data["Ramp"] = data["Demand"].diff().where(consecutive)
    data["Threshold status"] = "Threshold unset"
    exceeds = pd.Series(False, index=index)
    near = pd.Series(False, index=index)
    if threshold is not None:
        demand, lower, upper = data["Demand"], data["Lower"], data["Upper"]
        bounds = lower.notna() & upper.notna() & upper.ge(lower)
        exceeds = demand.ge(threshold)
        near = demand.notna() & ~exceeds & bounds & upper.ge(threshold)
        data["Headroom"] = threshold - demand
        data["Threshold status"] = np.select(
            [demand.isna(), exceeds & bounds & lower.ge(threshold), exceeds, near, bounds],
            ["Unavailable", "Lower bound reaches threshold", "Point reaches threshold",
             "Upper bound reaches threshold", "Below threshold"], default="Point below threshold · interval unavailable",
        )
    if ramp_limit is not None:
        data["Ramp alert"] = data["Ramp"].abs().ge(ramp_limit).where(data["Ramp"].notna(), pd.NA).astype("boolean")
    valid = data["Demand"].dropna()
    ramps = data["Ramp"].dropna()
    return GridAssessment(
        data, float(valid.max()) if not valid.empty else None, valid.idxmax() if not valid.empty else None,
        float(ramps.clip(lower=0).max()) if not ramps.empty else None,
        float(ramps.clip(upper=0).min()) if not ramps.empty else None,
        index[exceeds][0] if exceeds.any() else None,
        int(exceeds.sum()) if threshold is not None and not valid.empty else None,
        int(near.sum()) if threshold is not None and data.loc[valid.index, ["Lower", "Upper"]].notna().all(axis=1).any() else None,
    )


def apply_demand_scenario(reference: pd.Series, change_percent: float) -> pd.Series:
    """Apply a user-specified demand sensitivity assumption to a reference path."""
    if not math.isfinite(change_percent) or not -100 <= change_percent <= 200:
        raise ValueError("Demand change must be between −100% and +200%.")
    return reference * (1 + change_percent / 100)
