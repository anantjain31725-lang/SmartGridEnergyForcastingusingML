"""Issue-time weather access for a configured grid."""
from collections import OrderedDict
from threading import Lock
from time import monotonic

import numpy as np
import pandas as pd
import requests

from .grid_config import LiveGrid
from .grid_data import WEATHER, WEATHER_LIMITS

FIELDS = dict(zip(WEATHER, ("temperature_2m", "dew_point_2m", "relative_humidity_2m",
                            "wind_direction_10m", "wind_speed_10m", "surface_pressure")))
_CACHE = OrderedDict()
_CACHE_LOCK = Lock()


def cached_weather(grid: LiveGrid, requested: pd.DatetimeIndex) -> pd.DataFrame:
    """Cache validated weather for five minutes by coordinates and UTC hours."""
    key = (grid.latitude, grid.longitude, tuple(requested.tz_convert("UTC")))
    with _CACHE_LOCK:
        stored = _CACHE.get(key)
        if stored and monotonic() - stored[0] < 300:
            _CACHE.move_to_end(key)
            return stored[1].copy()
    result = fetch_weather(grid, requested)
    result.attrs["retrieved_at"] = pd.Timestamp.now(tz="UTC").isoformat()
    with _CACHE_LOCK:
        _CACHE[key] = (monotonic(), result.copy())
        _CACHE.move_to_end(key)
        while len(_CACHE) > 32:
            _CACHE.popitem(last=False)
    return result


def _request(params: dict) -> dict:
    for attempt in range(2):
        try:
            response = requests.get("https://api.open-meteo.com/v1/forecast", params=params, timeout=(2, 5))
            response.raise_for_status()
        except (requests.ConnectionError, requests.Timeout):
            if attempt:
                raise
            continue
        except requests.HTTPError as exc:
            if attempt or exc.response is None or exc.response.status_code not in {502, 503, 504}:
                raise
            continue
        return response.json()
    raise RuntimeError("Weather request did not return a response.")


def fetch_weather(grid: LiveGrid, requested: pd.DatetimeIndex) -> pd.DataFrame:
    """Retrieve UTC weather and interpolate to the grid clock when its offset is fractional."""
    data = _request({"latitude": grid.latitude, "longitude": grid.longitude, "hourly": ",".join(FIELDS.values()),
                     "forecast_days": 3, "timezone": "GMT", "timeformat": "unixtime",
                     "temperature_unit": "celsius", "wind_speed_unit": "kmh"})["hourly"]
    times = pd.DatetimeIndex(pd.to_datetime(data["time"], unit="s", utc=True))
    if times.has_duplicates or times.hasnans or not times.is_monotonic_increasing or (times != times.floor("h")).any():
        raise ValueError("Weather provider returned invalid hourly timestamps.")
    if len(times) == 0 or any(len(data[name]) != len(times) for name in FIELDS.values()):
        raise ValueError("Weather provider returned inconsistent hourly values.")
    values = pd.DataFrame({field: data[api_name] for field, api_name in FIELDS.items()}, index=times)
    requested = requested.tz_convert("UTC")
    starts, ends = requested.floor("h"), requested.ceil("h")
    before, after = values.reindex(starts).to_numpy(dtype=float), values.reindex(ends).to_numpy(dtype=float)
    limits = np.array(list(WEATHER_LIMITS.values()))
    if not ((before >= limits[:, 0]) & (before <= limits[:, 1]) &
            (after >= limits[:, 0]) & (after <= limits[:, 1])).all():
        raise ValueError("Weather provider returned missing or invalid values for this horizon.")
    weight = np.asarray((requested - starts) / pd.Timedelta(hours=1))[:, None]
    result = before + weight * (after - before)
    wind = WEATHER.index("wdir")
    difference = (after[:, wind] - before[:, wind] + 180) % 360 - 180
    result[:, wind] = (before[:, wind] + weight[:, 0] * difference) % 360
    if (result[:, 1] > result[:, 0] + 1).any():
        raise ValueError("Weather dew point exceeds air temperature.")
    return pd.DataFrame(result, index=requested, columns=list(WEATHER))
