"""Features shared by rolling-origin evaluation and operational inference."""
import warnings

import numpy as np
import pandas as pd

from .grid_data import HOUR, WEATHER

HORIZON = 24
HORIZONS = (1, 6, 12, 24)
LOOKBACK = 8 * 168
PROFILE_YEAR_HOURS = 52 * 168
BASELINES = {"previous_hour": 1, "previous_day": 24, "previous_week": 168}


def feature_matrix(
    history: np.ndarray,
    times: pd.DatetimeIndex,
    lead: int,
    weather: np.ndarray | None = None,
) -> np.ndarray:
    """Build one row per origin from values through the origin and target calendar."""
    hour = 2 * np.pi * (times.hour + times.minute / 60) / 24
    week = 2 * np.pi * times.day_of_week / 7
    year = 2 * np.pi * times.day_of_year / 365.25
    # Same target hour yesterday and last week are available for all 24 leads.
    data = [
        np.sin(hour), np.cos(hour), np.sin(week), np.cos(week), np.sin(year), np.cos(year),
        history[:, -1], history[:, -2], history[:, -6], history[:, -24],
        history[:, lead - 25], history[:, lead - 169],
        recent_mean(history, 6), recent_mean(history, 24), np.full(len(times), lead),
    ]
    if weather is not None:
        data.extend(weather.T)
    return np.column_stack(data)


def recent_mean(history: np.ndarray, hours: int) -> np.ndarray:
    """Return a past-only mean when at least three quarters of readings exist."""
    tail = history[:, -hours:]
    count = np.isfinite(tail).sum(axis=1)
    return np.divide(
        np.nansum(tail, axis=1), count, out=np.full(len(tail), np.nan), where=count >= .75 * hours
    )


def predict_paths(
    estimator: object,
    strategy: str,
    history: np.ndarray,
    origins: pd.DatetimeIndex,
    weather: np.ndarray | None = None,
) -> np.ndarray:
    """Predict 24 leads with repeated one-step inference or origin-fixed features."""
    weather_by_lead = (
        list(np.moveaxis(weather, 1, 0)) if weather is not None and weather.ndim == 3
        else [weather] * HORIZON
    )
    if strategy == "direct":
        features = [
            feature_matrix(history, origins + lead * HOUR, lead, wx)
            for lead, wx in enumerate(weather_by_lead, start=1)
        ]
        return np.maximum(0, estimator.predict(np.vstack(features)).reshape(24, len(origins)).T)
    if strategy != "recursive":
        raise ValueError(f"Unknown forecast strategy: {strategy}")
    paths = []
    working = history
    for lead, wx in enumerate(weather_by_lead, start=1):
        matrix = feature_matrix(working, origins + lead * HOUR, 1, wx)
        prediction = np.maximum(0, estimator.predict(matrix))
        paths.append(prediction)
        working = np.column_stack((working[:, 1:], prediction))
    return np.column_stack(paths)


def seasonal_profile(history: np.ndarray, offsets: np.ndarray) -> np.ndarray:
    """Estimate each requested hour from up to eight prior matching weekdays/hours."""
    positions = (offsets[:, None] - 1) % 168 - 168 - np.arange(8) * 168
    samples = history[:, positions]
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="All-NaN slice encountered")
        profile = np.nanmedian(samples, axis=2)
    return np.where(np.isfinite(samples).sum(axis=2) >= 4, profile, np.nan)


def baseline(history: np.ndarray, name: str) -> np.ndarray:
    """Hold the last hour or reuse the aligned seasonal reading, with last-value fill."""
    lag = BASELINES[name]
    if lag == 1:
        return np.repeat(history[:, -1:], HORIZON, axis=1)
    seasonal = history[:, -lag : -lag + HORIZON or None]
    return np.where(np.isfinite(seasonal), seasonal, history[:, -1:])


def weather_at(frame: pd.DataFrame, origins: pd.DatetimeIndex) -> np.ndarray:
    """Use only origin-hour weather as a persistence proxy for future conditions."""
    return frame.reindex(origins).loc[:, list(WEATHER)].to_numpy(dtype=float)
