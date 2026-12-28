"""Historical, live and estimated forecasts with explicit reliability metadata."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import logging
import math
from pathlib import Path
from threading import Lock
from typing import Literal

import joblib
import numpy as np
import pandas as pd
import requests
import sklearn
import xgboost
from threadpoolctl import threadpool_limits

from .grid_config import LiveGrid
from .grid_data import HOUR, ROOT, TARGETS, TIME, WEATHER, WEATHER_LIMITS, normalize_hourly, validate_hour
from .grid_features import (
    BASELINES, HORIZON, LOOKBACK, PROFILE_YEAR_HOURS, baseline, predict_paths, seasonal_profile, weather_at,
)
from .grid_reliability import prediction_bounds
from .grid_interval_bank import BANK, historical_offsets, load_interval_bank
from .grid_profiles import estimate_profiles, estimation_method
from .grid_registry import serving_release
from .grid_weather import cached_weather as fetch_weather

ARTIFACT_PATH = ROOT / "models/grid_v2.joblib"
SCHEMA = 2
LOGGER = logging.getLogger(__name__)
PREDICTION_LOCK = Lock()
Mode = Literal["historical", "live", "estimated"]


@dataclass(frozen=True)
class Forecast:
    points: pd.DataFrame
    metadata: dict


def load_bundle(path: Path = ARTIFACT_PATH, *, release: str | None = None) -> dict:
    """Load a trusted shipped bundle and require its supported serialization versions."""
    expected = path.with_suffix(".sha256").read_text(encoding="ascii").strip()
    with path.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
        if not hmac.compare_digest(digest, expected):
            raise ValueError("The trusted model file failed its SHA-256 integrity check.")
        handle.seek(0)
        bundle = joblib.load(handle)
    if (bundle.get("schema") != SCHEMA or set(bundle.get("targets", {})) != set(TARGETS)
            or bundle.get("sklearn") != sklearn.__version__ or bundle.get("xgboost") != xgboost.__version__):
        raise ValueError("Model bundle is incompatible with the installed dependencies. Install requirements.txt.")
    selected_release = serving_release(release)
    bundle["release"] = selected_release.identifier
    bundle["artifact_sha256"] = digest
    if path == ARTIFACT_PATH and selected_release.identifier == "3.0":
        bank = load_interval_bank()
        if str(bank.get("artifact_sha256", "")) != digest:
            raise ValueError("The interval calibration does not match the trusted point artifact.")
        bundle["interval_bank"] = bank
    return bundle


def latest_hour(now: pd.Timestamp, timezone: str) -> pd.Timestamp:
    """Find the most recent local-hour boundary without ambiguous DST rounding."""
    local = now.tz_convert(timezone)
    return now - pd.Timedelta(minutes=local.minute, seconds=local.second,
                              microseconds=local.microsecond, nanoseconds=local.nanosecond)


def default_historical_origin(archive: pd.DataFrame, bundle: dict) -> pd.Timestamp:
    """Choose the first calibrated origin with complete recent demand and weather."""
    required = archive.loc[:, [*TARGETS, *WEATHER]].notna().all(axis=1)
    eligible = required & required.shift(1, fill_value=False) & (
        (archive.index >= bundle["calibrated_at"]) & (archive.index <= archive.index.max() - 24 * HOUR)
    )
    return archive.index[eligible][0] if eligible.any() else bundle["calibrated_at"]


def _model_path(spec: dict, choice: str, history: np.ndarray, origin: pd.Timestamp,
                weather: np.ndarray | None) -> np.ndarray:
    if choice in BASELINES:
        return baseline(history, choice)[0]
    model = spec["models"][choice]
    inputs = weather if model["weather"] else None
    with PREDICTION_LOCK, threadpool_limits(limits=2, user_api="openmp"):
        return predict_paths(model["model"], model["strategy"], history, pd.DatetimeIndex([origin]), inputs)[0]


def forecast(
    archive: pd.DataFrame, bundle: dict, *, mode: Mode, origin: pd.Timestamp | None = None,
    observed: pd.DataFrame | None = None, grid: LiveGrid | None = None,
    now: pd.Timestamp | None = None, coverage: int = 90,
) -> Forecast:
    """Forecast the 24 hours after the information cutoff, with explicit fallbacks."""
    if mode not in ("historical", "live", "estimated") or coverage not in (80, 90, 95):
        raise ValueError("Select a supported forecasting mode and interval level.")
    now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now).tz_convert("UTC")
    requested = mode
    warnings: list[str] = []
    weather_source = "Unavailable"
    wx_frame = pd.DataFrame()
    quality_missing = None
    fallback = False
    if mode != "historical" and origin is not None:
        raise ValueError("A custom origin is supported only for historical simulation.")

    if mode == "live":
        if grid is None or observed is None or observed.empty:
            mode = "estimated"
            fallback = True
            warnings.append("Live mode needs a verified grid configuration and admitted demand observations.")
        else:
            cutoff = latest_hour(now, grid.timezone)
            try:
                history = normalize_hourly(observed, timezone=grid.timezone).loc[:cutoff]
            except ValueError as exc:
                history = pd.DataFrame(columns=TARGETS, index=pd.DatetimeIndex([], tz="UTC"))
                warnings.append(f"Verified demand failed timestamp or input validation. {exc}")
            final = history.reindex([cutoff]).loc[:, list(TARGETS)].to_numpy(dtype=float)
            if (now - cutoff).total_seconds() / 60 > grid.max_demand_age_minutes:
                mode = "estimated"
                fallback = True
                warnings.append("The latest closed demand hour exceeds the configured freshness limit.")
            elif not np.isfinite(final).all():
                mode = "estimated"
                fallback = True
                last = history.dropna(subset=list(TARGETS)).last_valid_index()
                warnings.append(f"No complete verified readings at the latest closed hour. Last verified hour: {last or 'unavailable'}.")
            else:
                upcoming = pd.date_range(cutoff + HOUR, periods=24, freq="h")
                try:
                    wx_frame = fetch_weather(grid, upcoming)
                    weather_source = "Open-Meteo forecast for the configured grid"
                except (requests.RequestException, ValueError, TypeError, KeyError, OverflowError) as exc:
                    LOGGER.warning("weather_forecast_unavailable error_type=%s", type(exc).__name__)
                    warnings.append("Current weather failed validation or was unavailable. Demand persistence is active.")
                    fallback = True
                warnings.append("Live model accuracy and interval coverage have not been verified with an operational feed.")
                if grid.weather_features and not wx_frame.empty:
                    warnings.append("Live weather features are experimental. The historical proxy test did not measure issued-weather skill.")

    if mode == "historical":
        if origin is None:
            origin = default_historical_origin(archive, bundle)
        cutoff = validate_hour(origin, utc=False)
        if cutoff < archive.index.min() or cutoff + 24 * HOUR > archive.index.max():
            raise ValueError("Choose a historical origin with 24 hours remaining inside the archive.")
        history = archive.loc[:cutoff]
        demand_stamp = history.dropna(subset=list(TARGETS)).last_valid_index()
        wx = weather_at(history, pd.DatetimeIndex([cutoff]))
        if np.isfinite(wx).all():
            wx_frame = pd.DataFrame(np.repeat(wx, 24, axis=0), columns=WEATHER,
                                    index=pd.date_range(cutoff + HOUR, periods=24, freq="h"))
            weather_source = "Weather observed at the origin, held constant"
        else:
            warnings.append("Origin weather is missing or invalid. Weather-independent forecasts remain available.")
        if cutoff < bundle["selected_at"]:
            warnings.append("The trained models were unavailable at this origin. Previous-week persistence is active.")
            fallback = True
    elif mode == "estimated":
        cutoff = latest_hour(now, grid.timezone if grid else "UTC")
        profile_clock = cutoff.tz_convert(grid.timezone if grid else "UTC").tz_localize(None)
        year = PROFILE_YEAR_HOURS * HOUR
        periods = max(1, math.ceil((profile_clock - archive.index.max()) / year))
        profile_anchor = profile_clock - periods * year
        available = archive.loc[:profile_clock]
        latest = available.dropna(subset=list(TARGETS)).last_valid_index()
        if latest is None:
            raise ValueError("The historical archive has no complete demand hours.")
        profile = estimation_method(float((profile_clock - latest) / (24 * HOUR)))
        history = available.loc[:profile_anchor] if profile == "seasonal_median" else available
        demand_stamp = history.dropna(subset=list(TARGETS)).last_valid_index()
        if demand_stamp is None:
            raise ValueError("The historical archive has no complete demand hours.")
        warnings.append(f"Estimated demand uses the {profile.replace('_', ' ')} profile on archived weekday/hour patterns.")
        if grid is None:
            warnings.append("Archive geography and timezone are unverified. UTC hour and weekday are used as profile keys.")
    else:
        demand_stamp = cutoff

    reference = demand_stamp if mode == "estimated" else cutoff
    upcoming = pd.date_range(cutoff + HOUR, periods=HORIZON, freq="h", name=TIME)
    window = pd.date_range(reference - (LOOKBACK - 1) * HOUR, reference, freq="h")
    aligned = history.reindex(window)
    quality_missing = int(aligned.iloc[-168:].loc[:, list(TARGETS)].isna().any(axis=1).sum())
    if quality_missing:
        warnings.append(f"{quality_missing} of the 168 recent hours in the demand quality window have missing readings.")
    records = pd.DataFrame(index=upcoming)
    methods, interval_methods = {}, {}
    uncertainty = []
    calendar_origin = cutoff.tz_convert(grid.timezone) if mode == "live" and grid else cutoff
    for target in TARGETS:
        spec = bundle["targets"][target]
        values = aligned[target].to_numpy(dtype=float)[None, :]
        low, high = spec["demand_range"]
        if np.isfinite(values[0, -1]) and not low <= values[0, -1] <= high:
            warnings.append(f"{target} latest reading is outside its training 0.5–99.5 percentile range.")
        recent = values[0, -25:-1]
        valid = recent[np.isfinite(recent)]
        if len(valid) >= 18:
            median = np.median(valid)
            mad = np.median(np.abs(valid - median))
            if abs(values[0, -1] - median) > max(6 * 1.4826 * mad, .1 * max(abs(median), 1)):
                warnings.append(f"{target} latest reading is anomalous relative to its previous 24 hours.")
        if mode == "estimated":
            local = upcoming.tz_convert(grid.timezone).tz_localize(None) if grid else upcoming.tz_localize(None)
            offsets = np.asarray((local - profile_clock) / HOUR, dtype=int)
            choice = profile
            origin_position = np.array([int((profile_clock - archive.index[0]) / HOUR)])
            cutoff_position = np.array([archive.index.get_loc(latest)])
            point = estimate_profiles(archive[target].to_numpy(dtype=float), origin_position, cutoff_position, offsets)[choice][0]
        else:
            choice = spec[mode]
            wx = None if wx_frame.empty else wx_frame.iloc[:1].loc[:, list(WEATHER)].to_numpy()
            if mode == "live" and grid and grid.weather_features and not wx_frame.empty:
                weather_choice = spec["historical"]
                if weather_choice.endswith("_weather"):
                    choice = weather_choice
                    wx = wx_frame.loc[:, list(WEATHER)].to_numpy()[None, :, :]
                    bounds = np.asarray(spec["weather_range"])
                    outside = ((wx < bounds[:, 0]) | (wx > bounds[:, 1])).any(axis=(0, 1))
                    for field, flag in zip(WEATHER, outside):
                        warning = f"Live {field} falls outside the training 0.5–99.5 percentile range."
                        if flag and warning not in warnings:
                            warnings.append(warning)
            if mode == "historical" and cutoff < bundle["selected_at"]:
                choice = "previous_week"
            elif (mode == "live" and wx_frame.empty) or not np.isfinite(values[0, -1]) or (
                choice.endswith("_weather") and wx is None
            ):
                choice = spec["fallback"]
                fallback = True
            point = _model_path(spec, choice, values[:, -168:], calendar_origin, wx)
            if choice in BASELINES and not np.isfinite(point).all():
                profile = seasonal_profile(values, np.arange(1, 25))[0]
                point = np.where(np.isfinite(point), point, profile)
                choice = f"{choice}_with_profile"
                fallback = True
        if not np.isfinite(point).all():
            warnings.append(f"{target} forecast has unavailable hours because aligned history is insufficient.")
        methods[target] = choice
        records[target] = point
        radii = spec["radii"].get(choice, {}).get(coverage)
        bank = bundle.get("interval_bank")
        offsets = historical_offsets(bank, bundle["version"], target, cutoff, coverage) if (
            mode == "historical" and choice == spec["historical"] and bank is not None
        ) else None
        if offsets is not None:
            lower, upper = np.maximum(0, point + offsets[0]), np.maximum(0, point + offsets[1])
            interval_methods[target] = str(bank["methods"][TARGETS.index(target)])
        elif mode == "historical" and cutoff >= bundle["calibrated_at"] and radii is not None:
            lower, upper = prediction_bounds(point, radii)
            interval_methods[target] = "symmetric"
        else:
            lower = upper = np.full(24, np.nan)
        uncertainty.append(bool(np.isfinite(lower).all()))
        records[f"{target}_lower"] = lower
        records[f"{target}_upper"] = upper

    records.insert(0, "lead", np.arange(1, 25))
    for field in WEATHER:
        records[field] = wx_frame[field].reindex(upcoming) if field in wx_frame else np.nan
    available = "available" if all(uncertainty) else "partial" if any(uncertainty) else "unavailable"
    if available != "available":
        warnings.append("Calibrated uncertainty is shown only where the method and information cutoff support it.")
    if mode == "estimated":
        age = (now.tz_localize(None) - demand_stamp) / HOUR
    elif mode == "historical":
        age = (cutoff - demand_stamp) / HOUR if demand_stamp is not None else None
    else:
        age = (now - demand_stamp) / HOUR
    metadata = {
        "generated_at": now.isoformat(), "origin": cutoff.isoformat(), "demand_timestamp": (
            demand_stamp.isoformat() if demand_stamp is not None else None
        ), "demand_age_hours": age, "age_basis": (
            "historical origin" if mode == "historical" else "clock comparison; archive timezone unverified"
            if mode == "estimated" else "forecast generation time"
        ), "mode": mode, "requested_mode": requested, "weather_source": weather_source,
        "model_version": bundle["version"], "horizon_hours": HORIZON, "methods": methods,
        "serving_release": bundle.get("release", "custom"),
        "interval_methods": interval_methods, "validation_version": "2.1",
        "warnings": warnings, "fallback": fallback, "uncertainty": available, "coverage_level": coverage,
        "missing_recent_hours": quality_missing, "timezone": (
            grid.timezone if grid and mode != "historical" else "archive clock" if mode == "historical" else "UTC"
        ),
        "verified_source": grid.provenance if grid and mode == "live" else None,
        "profile_anchor": profile_anchor.isoformat() if mode == "estimated" and profile == "seasonal_median" else None,
        "weather_retrieved_at": wx_frame.attrs.get("retrieved_at"),
        "max_live_demand_age_minutes": grid.max_demand_age_minutes if grid else None,
    }
    LOGGER.info("forecast mode=%s origin=%s fallback=%s uncertainty=%s", mode, cutoff, fallback, available)
    return Forecast(records, metadata)


def simulate_weather(archive: pd.DataFrame, bundle: dict, origin: pd.Timestamp,
                     target: str, weather: dict[str, float]) -> tuple[pd.DataFrame, list[str]]:
    """Compare a user-defined constant weather path against origin-persisted weather."""
    origin = validate_hour(origin, utc=False)
    if origin < bundle["selected_at"] or origin + 24 * HOUR > archive.index.max():
        raise ValueError("Choose an origin in the post-selection historical simulation period.")
    reference = weather_at(archive.loc[:origin], pd.DatetimeIndex([origin]))
    values = np.asarray([[weather[field] for field in WEATHER]], dtype=float)
    limits = np.asarray(list(WEATHER_LIMITS.values()))
    if not ((values >= limits[:, 0]) & (values <= limits[:, 1])).all() or values[0, 1] > values[0, 0]:
        raise ValueError("Weather inputs are outside physical limits or dew point exceeds temperature.")
    if not np.isfinite(reference).all():
        raise ValueError("Reference weather is missing at this origin.")
    history = archive[target].reindex(pd.date_range(origin - 167 * HOUR, origin, freq="h")).to_numpy()[None, :]
    if not np.isfinite(history[:, -2:]).all():
        raise ValueError("The two latest demand readings must be present for a scenario comparison.")
    spec = bundle["targets"][target]
    choice = spec["scenario"]
    normal = _model_path(spec, choice, history, origin, reference)
    scenario = _model_path(spec, choice, history, origin, values)
    bounds = np.asarray(spec["weather_range"])
    outside = (values[0] < bounds[:, 0]) | (values[0] > bounds[:, 1])
    warnings = [f"{field} falls outside the training 0.5–99.5 percentile range." for field, flag in zip(WEATHER, outside) if flag]
    result = pd.DataFrame({"Reference": normal, "Scenario": scenario, "Difference": scenario - normal},
                          index=pd.date_range(origin + HOUR, periods=24, freq="h", name=TIME))
    return result, warnings
