"""Historical residuals for the shipped point models and as-of interval replay."""
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from .grid_data import ROOT, TARGETS
from .grid_features import BASELINES, baseline, predict_paths, weather_at
from .grid_intervals import LEVELS, METHODS, evaluate_intervals, interval_offsets, interval_statistics

BANK = ROOT / "reports/v21_interval_bank.npz"


@lru_cache(maxsize=2)
def load_interval_bank(path: Path = BANK) -> dict:
    """Read numeric residual history without enabling object deserialization."""
    with np.load(path, allow_pickle=False) as packed:
        return dict(packed)


def historical_offsets(bank: dict, version: str, target: str, origin: pd.Timestamp,
                       coverage: int) -> tuple[np.ndarray, np.ndarray] | None:
    """Use only complete forecast windows known by the requested historical origin."""
    if str(bank["version"]) != version or origin < pd.Timestamp(str(bank["calibration_end"])):
        return None
    ordinal = TARGETS.index(target)
    origin_stamps = bank["origins"].astype("datetime64[h]")
    affirmed = origin_stamps + np.timedelta64(24, "h") <= origin.to_datetime64()
    cal = bank["calibration"].astype(bool)
    errors, seasons = bank["errors"][ordinal], bank["seasons"]
    recent = affirmed & ~cal
    method = str(bank["methods"][ordinal])
    if method != "adaptive":
        usable = cal if method in {"symmetric", "asymmetric"} else cal | recent
        return interval_offsets(errors[usable], np.full(24, round(1 - coverage / 100, 8)), method,
                                seasons[usable], origin.month % 12 // 3)
    # Replay adaptive state. Dummy zero forecasts at the requested origin
    # cannot update the state, and their bounds would clip signed offsets.
    # Use a large positive reference to preserve offsets exactly.
    sentinel = float(max(1., 1 + np.nanmax(np.abs(errors[cal | recent]))))
    point = np.full((recent.sum() + 1, 24), sentinel)
    actual = np.vstack((errors[recent] + sentinel, np.full((1, 24), np.nan)))
    level = coverage / 100
    low, high = evaluate_intervals(errors[cal], seasons[cal], actual, point,
                                   np.append(seasons[recent], origin.month % 12 // 3),
                                   level, method)
    return low[-1] - sentinel, high[-1] - sentinel


def build(archive: pd.DataFrame, bundle: dict) -> dict:
    """Build initial calibration and retrospective, timestamped forecast residuals."""
    times = archive.index
    start = times.get_loc(bundle["selected_at"])
    middle = times.get_loc(bundle["calibrated_at"])
    positions = np.concatenate((np.arange(start, middle - 23, 25), np.arange(middle, len(times) - 24, 25)))
    origins = times[positions]
    cal = positions < middle
    seasons = origins.month.to_numpy() % 12 // 3
    weather = weather_at(archive, origins)
    collected, selected, reports = [], [], []
    for target in TARGETS:
        values = archive[target].to_numpy()
        histories = values[positions[:, None] - np.arange(167, -1, -1)]
        actual = values[positions[:, None] + np.arange(1, 25)]
        available = np.isfinite(histories[:, -1])
        spec = bundle["targets"][target]
        key = spec["historical"]
        if key in BASELINES:
            predictions = baseline(histories, key)
        else:
            model = spec["models"][key]
            predictions = predict_paths(model["model"], model["strategy"], histories, origins,
                                        weather if model["weather"] else None)
            if model["weather"]:
                available &= np.isfinite(weather).all(axis=1)
        predictions[~available] = np.nan
        actual[~available] = np.nan
        error = actual - predictions
        collected.append(error)
        split = int(cal.sum() / 2)
        first = np.arange(len(origins)) < split
        probe = cal & ~first
        scores = {}
        for method in METHODS:
            stats = []
            for level in LEVELS:
                low, high = evaluate_intervals(error[first], seasons[first], actual[probe],
                                               predictions[probe], seasons[probe], level, method)
                stats.append(interval_statistics(actual[probe], low, high, level))
            if all(item["samples"] >= .95 * item["eligible"] for item in stats):
                scores[method] = sum(item["interval_score"] for item in stats)
        choice = min(scores, key=scores.get) if scores else "symmetric"
        selected.append(choice)
        for reporting in ("v2_fixed", "v21_serving", *METHODS):
            method = choice if reporting == "v21_serving" else "symmetric" if reporting == "v2_fixed" else reporting
            for level in LEVELS:
                low, high = evaluate_intervals(error[cal], seasons[cal], actual[~cal], predictions[~cal],
                                               seasons[~cal], level, method)
                if reporting == "v2_fixed":
                    radius = np.asarray(spec["radii"][key][round(level * 100)], dtype=float)
                    low, high = np.maximum(0, predictions[~cal] - radius), predictions[~cal] + radius
                for lead in range(24):
                    reports.append({"target": target, "method": reporting, "selected_method": method,
                                    "nominal_pct": round(level * 100), "lead": lead + 1,
                                    **interval_statistics(actual[~cal, lead], low[:, lead], high[:, lead], level)})
    np.savez_compressed(BANK, version=bundle["version"], artifact_sha256=bundle["artifact_sha256"],
                        calibration_end=str(bundle["calibrated_at"]),
                        origins=origins.to_numpy().astype("datetime64[h]"), calibration=cal, seasons=seasons,
                        methods=np.asarray(selected), errors=np.asarray(collected))
    pd.DataFrame(reports).to_csv(ROOT / "reports/v21_serving_intervals.csv", index=False, float_format="%.6f")
    return dict(zip(TARGETS, selected))


if __name__ == "__main__":
    from threadpoolctl import threadpool_limits

    from .grid_data import load_hourly
    from .grid_forecast import load_bundle

    with threadpool_limits(limits=2):
        print(json.dumps(build(load_hourly(), load_bundle(release="2.0-compat")), indent=2))
