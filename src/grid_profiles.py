"""Calendar estimates that do not use demand after the last available observation."""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd

from .grid_features import LOOKBACK, PROFILE_YEAR_HOURS, seasonal_profile

PROFILE_METHODS = ("seasonal_median", "calendar_median", "multi_year_weighted", "trend_adjusted")


def estimation_method(age_days: float) -> str:
    """Use the previous-year profile near a year and smoother profiles otherwise."""
    if age_days < 60:
        return "calendar_median"
    if 275 <= age_days <= 455:
        return "seasonal_median"
    return "multi_year_weighted"


def _median(samples: np.ndarray) -> np.ndarray:
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="All-NaN slice encountered")
        median = np.nanmedian(samples, axis=-1)
    return np.where(np.isfinite(samples).sum(axis=-1) >= 4, median, np.nan)


def estimate_profiles(values: np.ndarray, origins: np.ndarray, cutoff: np.ndarray,
                      offsets: np.ndarray | None = None) -> dict[str, np.ndarray]:
    """Generate comparable estimates using only timestamps at or before each cutoff.

    Positions are integer hours on the regular archive clock. Origin positions may
    extend beyond the end of the archive. Negative history positions are missing.
    """
    origins, cutoff = np.asarray(origins, dtype=int), np.asarray(cutoff, dtype=int)
    leads = np.arange(1, 25) if offsets is None else np.asarray(offsets, dtype=int)
    future = origins[:, None] + leads
    cutoff = np.minimum(np.minimum(cutoff, origins), len(values) - 1)

    def take(positions: np.ndarray) -> np.ndarray:
        return np.where((positions >= 0) & (positions < len(values)),
                        values[np.clip(positions, 0, len(values) - 1)], np.nan)

    years = np.maximum(1, np.ceil((origins - cutoff) / PROFILE_YEAR_HOURS).astype(int))
    anchor = origins - years * PROFILE_YEAR_HOURS
    archive = take(anchor[:, None] - np.arange(LOOKBACK - 1, -1, -1))
    baseline = seasonal_profile(archive, leads)

    # Match weekday and hour, comparing distance in a 52-week seasonal cycle.
    last = future - 168 * np.maximum(1, -((cutoff[:, None] - future) // 168))
    positions = last[:, :, None] - 168 * np.arange(156)
    samples = take(positions)
    lag_weeks = (future[:, :, None] - positions) / 168
    seasonal_distance = np.abs((lag_weeks + 26) % 52 - 26)
    seasonal = seasonal_distance <= 7
    calendar = _median(np.where(seasonal, samples, np.nan))
    # Wider calendar kernel smooths near seasonal boundaries; older regimes
    # lose influence with a 52-week half-life relative to the available cutoff.
    weights = np.exp(-.5 * (seasonal_distance / 5) ** 2 - np.log(2) * (last[:, :, None] - positions) / PROFILE_YEAR_HOURS)
    weights = np.where(np.isfinite(samples) & (seasonal_distance <= 12), weights, 0.)
    enough = (weights > 0).sum(axis=-1) >= 4
    denom = weights.sum(axis=-1)
    clean = np.nan_to_num(samples, nan=0.)
    multi_year = np.divide((clean * weights).sum(axis=-1), denom, out=np.full(denom.shape, np.nan), where=enough)
    recent = take(cutoff[:, None] - np.arange(28 * 24))
    prior = take(cutoff[:, None] - PROFILE_YEAR_HOURS - np.arange(28 * 24))
    # Compare identical hours across identical weekday phases.
    paired = np.isfinite(recent) & np.isfinite(prior)
    recent_sum = np.where(paired, recent, 0).sum(axis=1)
    prior_sum = np.where(paired, prior, 0).sum(axis=1)
    growth = np.clip(np.divide(recent_sum, prior_sum, out=np.ones(len(cutoff)),
                               where=(prior_sum > 0) & (paired.sum(axis=1) >= 336)), .75, 1.30)
    factors = growth[:, None, None] ** np.minimum(lag_weeks / 52, 2)
    trend = np.divide((clean * weights * factors).sum(axis=-1), denom,
                      out=np.full(denom.shape, np.nan), where=enough)
    return dict(zip(PROFILE_METHODS, (baseline, calendar, multi_year, trend)))
