"""Train and compare 24-hour forecasts with disjoint chronological evaluation periods."""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from time import perf_counter

import joblib
import matplotlib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits
from xgboost import XGBRegressor
import xgboost

from .grid_data import HOUR, HOURLY_PATH, ROOT, TARGETS, WEATHER, load_hourly
from .grid_features import (
    BASELINES, HORIZON, HORIZONS, LOOKBACK, PROFILE_YEAR_HOURS, baseline, feature_matrix, predict_paths,
    seasonal_profile, weather_at,
)
from .grid_forecast import ARTIFACT_PATH, SCHEMA
from .grid_reliability import LEVELS, calibrate, error_metrics, prediction_bounds

matplotlib.use("Agg")
from matplotlib import pyplot as plt

REPORT_DIR = ROOT / "reports"
LOGGER = logging.getLogger(__name__)


def estimator(name: str):
    """Return a model with fold-local imputation and bounded training parallelism."""
    if name == "ridge":
        return make_pipeline(SimpleImputer(), StandardScaler(), Ridge(alpha=20))
    if name == "hgb":
        return make_pipeline(SimpleImputer(), HistGradientBoostingRegressor(
            max_iter=140, max_leaf_nodes=31, learning_rate=.08, random_state=42, early_stopping=False
        ))
    if name == "random_forest":
        return make_pipeline(SimpleImputer(), RandomForestRegressor(
            n_estimators=32, max_depth=12, min_samples_leaf=8, random_state=42, n_jobs=2
        ))
    if name == "xgboost":
        return make_pipeline(SimpleImputer(), XGBRegressor(
            n_estimators=130, max_depth=5, learning_rate=.08, random_state=42, n_jobs=2, tree_method="hist"
        ))
    raise ValueError(f"Unknown estimator: {name}")


def histories(values: np.ndarray, origins: np.ndarray, size: int) -> np.ndarray:
    """Gather aligned histories ending at each origin index."""
    return values[origins[:, None] - np.arange(size - 1, -1, -1)]


def training_matrix(
    values: np.ndarray, times: pd.DatetimeIndex, weather: np.ndarray | None,
    stop: int, strategy: str,
) -> tuple[np.ndarray, np.ndarray]:
    """Fit on origin-label pairs wholly contained in the training period."""
    leads = (1,) if strategy == "recursive" else range(1, 25)
    matrices, labels = [], []
    for lead in leads:
        origins = np.arange(LOOKBACK - 1, stop - lead, 1 if strategy == "recursive" else 5)
        good = np.isfinite(values[origins]) & np.isfinite(values[origins + lead])
        origins = origins[good]
        wx = weather[origins] if weather is not None else None
        matrices.append(feature_matrix(histories(values, origins, 168), times[origins + lead], lead, wx))
        labels.append(values[origins + lead])
    return np.vstack(matrices), np.concatenate(labels)


def compare(actual: np.ndarray, predicted: np.ndarray) -> list[dict]:
    """Score pooled leads, four requested horizons and complete-window peaks."""
    rows = [{"lead": "all", **error_metrics(actual.ravel(), predicted.ravel())}]
    for lead in HORIZONS:
        rows.append({"lead": str(lead), **error_metrics(actual[:, lead - 1], predicted[:, lead - 1])})
    good = (np.isfinite(actual) & np.isfinite(predicted)).all(axis=1)
    actual, predicted = actual[good], predicted[good]
    peak = error_metrics(actual.max(axis=1), predicted.max(axis=1))
    peak["peak_timing_mae_hours"] = float(np.abs(actual.argmax(axis=1) - predicted.argmax(axis=1)).mean()) if good.any() else np.nan
    return [*rows, {"lead": "peak", **peak}]


def legacy_features(history: np.ndarray, times: pd.DatetimeIndex, weather: np.ndarray) -> np.ndarray:
    """Recreate the earlier hourly feature recipe for a same-period comparator."""
    hour, weekday, year = times.hour, times.day_of_week, times.day_of_year
    return np.column_stack([
        np.sin(2 * np.pi * hour / 24), np.cos(2 * np.pi * hour / 24),
        np.sin(2 * np.pi * weekday / 7), np.cos(2 * np.pi * weekday / 7),
        np.sin(2 * np.pi * year / 365.25), np.cos(2 * np.pi * year / 365.25), weekday >= 5,
        weather, history[:, [-1, -2, -24, -168]],
        history[:, -24:].mean(axis=1), history.mean(axis=1),
    ])


def legacy_paths(model, history: np.ndarray, times: pd.DatetimeIndex, weather: np.ndarray) -> np.ndarray:
    """Run the re-fitted legacy HGB recursively with origin-persisted weather."""
    paths = []
    for lead in range(1, 25):
        point = np.maximum(0, model.predict(legacy_features(history, times + lead * HOUR, weather)))
        paths.append(point)
        history = np.column_stack((history[:, 1:], point))
    return np.column_stack(paths)


def run(data_path: Path = HOURLY_PATH) -> dict:
    """Produce a versioned bundle, selection/test metrics, calibration and test residuals."""
    from .train_morocco_hourly import new_model

    start = perf_counter()
    frame = load_hourly(data_path)
    times = frame.index
    fit_end, select_end, cal_end = (int(len(frame) * fraction) for fraction in (.55, .70, .85))
    boundaries = {"selection": (fit_end, select_end), "calibration": (select_end, cal_end), "test": (cal_end, len(times))}
    all_origins = {name: np.arange(left - 1, right - HORIZON, 25) for name, (left, right) in boundaries.items()}
    weather = weather_at(frame, times)
    artifact = {
        "schema": SCHEMA, "sklearn": sklearn.__version__, "xgboost": xgboost.__version__,
        "version": f"2.0-{hashlib.sha256(data_path.read_bytes()).hexdigest()[:10]}",
        "selected_at": times[select_end - 1], "calibrated_at": times[cal_end - 1],
        "fit_end": times[fit_end - 1], "targets": {},
    }
    metrics, cover, residuals, fit_stats = [], [], [], []
    for target in TARGETS:
        LOGGER.info("training target=%s", target)
        values = frame[target].to_numpy()
        origins = {name: rows[np.isfinite(values[rows])] for name, rows in all_origins.items()}
        actual = {name: values[rows[:, None] + np.arange(1, 25)] for name, rows in origins.items()}
        history = {name: histories(values, rows, 168) for name, rows in origins.items()}
        candidates = {name: {} for name in boundaries}
        for name in boundaries:
            for baseline_name in BASELINES:
                candidates[name][baseline_name] = baseline(history[name], baseline_name)
            profile = seasonal_profile(
                histories(values, origins[name] - PROFILE_YEAR_HOURS, LOOKBACK), np.arange(1, 25)
            )
            candidates[name]["weekly_profile"] = profile

        fitted = {}
        for strategy in ("recursive", "direct"):
            for use_weather in (False, True):
                matrix, labels = training_matrix(values, times, weather if use_weather else None, fit_end, strategy)
                families = ("hgb",) if use_weather else ("ridge", "hgb", "random_forest", "xgboost")
                for family in families:
                    key = f"{family}_{strategy}" + ("_weather" if use_weather else "")
                    model = estimator(family)
                    fit_start = perf_counter()
                    model.fit(matrix, labels)
                    fit_stats.append({"target": target, "model": key, "seconds": perf_counter() - fit_start, "fit_rows": len(labels)})
                    fitted[key] = {"model": model, "strategy": strategy, "weather": use_weather}
                    for partition, rows in origins.items():
                        candidates[partition][key] = predict_paths(
                            model, strategy, history[partition], times[rows], weather[rows] if use_weather else None
                        )
                    LOGGER.info("fit target=%s model=%s seconds=%.2f", target, key, fit_stats[-1]["seconds"])

        # Refit the previous hourly recipe on the same training partition. One-step
        # selection follows the previous trainer, but future realized weather is excluded at scoring.
        legacy_rows = np.arange(LOOKBACK - 1, fit_end - 1)
        valid = np.isfinite(values[legacy_rows + 1])
        legacy_rows = legacy_rows[valid]
        old = new_model()
        old.fit(legacy_features(histories(values, legacy_rows, 168), times[legacy_rows + 1], weather[legacy_rows + 1]), values[legacy_rows + 1])
        for name, rows in origins.items():
            candidates[name]["legacy_hgb"] = legacy_paths(old, history[name], times[rows], weather[rows])
        legacy_key = min(
            ("legacy_hgb", "previous_hour", "previous_day"),
            key=lambda key: error_metrics(actual["selection"][:, 0], candidates["selection"][key][:, 0])["mae"],
        )
        for name in boundaries:
            candidates[name]["legacy_one_step_selected"] = candidates[name][legacy_key]
        # Weather variants are eligible for historical simulation. Live scoring uses
        # the weather-free winner until an archived, issue-time weather feed is verified.
        pool = [*fitted, *BASELINES]
        def selection_score(key: str) -> float:
            return error_metrics(actual["selection"].ravel(), candidates["selection"][key].ravel())["mae"]

        selected = min(pool, key=selection_score)
        live = min((key for key in pool if not key.endswith("_weather")), key=selection_score)
        fallback = min(BASELINES, key=selection_score)
        scenario = min((key for key in fitted if key.endswith("_weather")), key=selection_score)
        radii = {key: calibrate(actual["calibration"], candidates["calibration"][key]) for key in {selected, live, fallback, "weekly_profile"}}
        last = values[:fit_end]
        artifact["targets"][target] = {
            "historical": selected, "live": live, "fallback": fallback, "scenario": scenario,
            "legacy": legacy_key, "models": {key: fitted[key] for key in {selected, live, scenario} if key in fitted},
            "radii": radii, "demand_range": np.nanquantile(last, [.005, .995]).tolist(),
            "weather_range": np.nanquantile(weather[:fit_end], [.005, .995], axis=0).T.tolist(),
        }
        for partition in ("selection", "test"):
            summaries = {key: compare(actual[partition], prediction) for key, prediction in candidates[partition].items()}
            reference = summaries["previous_day"]
            for key, rows in summaries.items():
                for row, base in zip(rows, reference):
                    improvement = 100 * (1 - row["mae"] / base["mae"]) if base.get("mae") and row.get("mae") is not None else np.nan
                    metrics.append({"period": partition, "target": target, "model": key, "selected": key == selected,
                                    "mae_gain_vs_day_pct": improvement if key != "weekly_profile" else np.nan, **row})
        test_actual = actual["test"]
        for key, levels in sorted(radii.items()):
            prediction = candidates["test"][key]
            for level in LEVELS:
                level = int(level * 100)
                lower, upper = prediction_bounds(prediction, levels[level])
                for lead in range(1, 25):
                    available = np.isfinite(test_actual[:, lead - 1]) & np.isfinite(lower[:, lead - 1])
                    inside = (test_actual[:, lead - 1] >= lower[:, lead - 1]) & (test_actual[:, lead - 1] <= upper[:, lead - 1])
                    cover.append({"target": target, "model": key, "nominal_pct": level, "lead": lead,
                                  "samples": int(available.sum()), "coverage_pct": 100 * inside[available].mean() if available.any() else np.nan})
        leads = np.arange(1, 25)
        residuals.append(pd.DataFrame({
            "target": target, "origin": np.repeat(times[origins["test"]], 24),
            "lead": np.tile(leads, len(origins["test"])),
            "actual": test_actual.ravel(), "prediction": candidates["test"][selected].ravel(),
        }).dropna())
        LOGGER.info("selected target=%s historical=%s live=%s previous=%s", target, selected, live, legacy_key)

    ARTIFACT_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, ARTIFACT_PATH, compress=3)
    checksum = hashlib.sha256(ARTIFACT_PATH.read_bytes()).hexdigest()
    ARTIFACT_PATH.with_suffix(".sha256").write_text(checksum + "\n", encoding="ascii")
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    metric_table = pd.DataFrame(metrics)
    metric_table.to_csv(REPORT_DIR / "v2_metrics.csv", index=False, float_format="%.5f")
    pd.DataFrame(cover).to_csv(REPORT_DIR / "v2_coverage.csv", index=False, float_format="%.5f")
    pd.concat(residuals).to_csv(REPORT_DIR / "v2_residuals.csv.gz", index=False, float_format="%.4f",
                               compression={"method": "gzip", "mtime": 0})
    pd.DataFrame(fit_stats).to_csv(REPORT_DIR / "v2_training.csv", index=False, float_format="%.4f")
    plot_results(metric_table)
    summary = {
        "version": artifact["version"], "fit_end": str(artifact["fit_end"]),
        "selection_end": str(artifact["selected_at"]), "calibration_end": str(artifact["calibrated_at"]),
        "test_end": str(times[-1]), "candidate_origins": {name: len(rows) for name, rows in all_origins.items()},
        "selected": {key: {mode: spec[mode] for mode in ("historical", "live", "legacy", "fallback", "scenario")}
                     for key, spec in artifact["targets"].items()},
        "train_seconds": round(perf_counter() - start, 2), "artifact_bytes": ARTIFACT_PATH.stat().st_size,
    }
    (REPORT_DIR / "v2_experiment.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def plot_results(metrics: pd.DataFrame) -> None:
    """Plot holdout lead errors for the selected, re-fitted legacy and day baseline."""
    fig, axes = plt.subplots(2, 2, figsize=(10, 7), layout="constrained")
    test = metrics[(metrics["period"] == "test") & metrics["lead"].isin(map(str, HORIZONS))]
    for axis, target in zip(axes.flat, TARGETS):
        rows = test[test["target"] == target]
        for label, subset in (
            ("Selected", rows[rows["selected"]]),
            ("Legacy selection recipe", rows[rows["model"] == "legacy_one_step_selected"]),
            ("Previous day", rows[rows["model"] == "previous_day"]),
        ):
            axis.plot(subset["lead"].astype(int), subset["mae"], "o-", label=label)
        axis.set(title=target if target == TARGETS[-1] else f"Zone {TARGETS.index(target) + 1}",
                 xlabel="Forecast lead (hours)", ylabel="MAE (source units)", xticks=HORIZONS)
        axis.grid(alpha=.2)
    axes[0, 0].legend(fontsize=8)
    fig.savefig(REPORT_DIR / "v2_horizon_mae.png", dpi=145)
    plt.close(fig)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    with threadpool_limits(limits=2):
        print(json.dumps(run(), indent=2))
