"""Nested chronological validation for forecasting, profiles and uncertainty."""
from __future__ import annotations

import json
import logging
from time import perf_counter

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import ElasticNet
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits
from xgboost import XGBRegressor

from .grid_data import ROOT, TARGETS, WEATHER, load_hourly
from .grid_features import BASELINES, HORIZONS, baseline, predict_paths, weather_at
from .grid_intervals import LEVELS, METHODS, evaluate_intervals, interval_statistics
from .grid_profiles import PROFILE_METHODS, estimate_profiles
from .grid_reliability import error_metrics
from .train_v2 import estimator, histories, training_matrix

LOG = logging.getLogger(__name__)
REPORTS = ROOT / "reports"
AGES = (7, 30, 90, 180, 365, 730)
OLD = [(family, strategy, False) for strategy in ("recursive", "direct")
       for family in ("ridge", "hgb", "random_forest", "xgboost")]
OLD += [("hgb", strategy, True) for strategy in ("recursive", "direct")]
NEW = [(family, "direct", False) for family in ("elastic_net", "hgb_small", "xgb_shallow", "xgb_deep", "lightgbm")]


def candidate(name: str):
    if name == "elastic_net":
        return make_pipeline(SimpleImputer(), StandardScaler(), ElasticNet(alpha=.25, l1_ratio=.15, max_iter=2500, random_state=42))
    if name == "hgb_small":
        return make_pipeline(SimpleImputer(), HistGradientBoostingRegressor(
            max_iter=175, max_leaf_nodes=15, min_samples_leaf=40, learning_rate=.07,
            l2_regularization=2., random_state=42, early_stopping=False))
    if name in {"xgb_shallow", "xgb_deep"}:
        depth, iterations = (3, 220) if name == "xgb_shallow" else (6, 170)
        return make_pipeline(SimpleImputer(), XGBRegressor(
            max_depth=depth, n_estimators=iterations, learning_rate=.045, subsample=.85,
            colsample_bytree=.85, reg_lambda=3., n_jobs=2, tree_method="hist", random_state=42))
    if name == "lightgbm":
        from lightgbm import LGBMRegressor

        return make_pipeline(SimpleImputer(), LGBMRegressor(
            n_estimators=155, num_leaves=24, min_child_samples=35, learning_rate=.06, n_jobs=2,
            random_state=42, verbosity=-1, deterministic=True, force_col_wise=True))
    return estimator(name)


def folds(n: int) -> list[dict]:
    """Return nested fit/selection/calibration partitions and disjoint outer assessments."""
    boundaries = [int(n * share) for share in (.66, .77, .88)] + [n]
    return [
        {"fold": i + 1, "fit_end": left - int(n * .16), "selection_end": left - int(n * .085),
         "calibration_end": left, "test_end": right}
        for i, (left, right) in enumerate(zip(boundaries, boundaries[1:]))
    ]


def partition_origins(bounds: dict, values: np.ndarray) -> dict[str, np.ndarray]:
    """A 25-hour stride rotates forecast times and allows previous outcomes to mature."""
    edges = (bounds["fit_end"], bounds["selection_end"], bounds["calibration_end"], bounds["test_end"])
    result = {}
    for name, left, right in zip(("select", "calibrate", "test"), edges, edges[1:]):
        origins = np.arange(left - 1, right - 24, 25)
        result[name] = origins[np.isfinite(values[origins])]
    return result


def model_key(family: str, strategy: str, wx: bool) -> str:
    return f"{family}_{strategy}" + ("_weather" if wx else "")


def _mae(y: np.ndarray, p: np.ndarray) -> float:
    score = error_metrics(y.ravel(), p.ravel())
    return score.get("mae", np.inf)


def train_predictions(values, times, weather, origins, train_end, model_defs, cache, timing, target, fold):
    history = {name: histories(values, rows, 168) for name, rows in origins.items()}
    paths = {name: {key: baseline(history[name], key) for key in BASELINES} for name in origins}
    matrices = {}
    for family, strategy, wx in model_defs:
        key = model_key(family, strategy, wx)
        if (key, train_end) not in cache:
            if (strategy, wx) not in matrices:
                matrices[strategy, wx] = training_matrix(values, times, weather if wx else None, train_end, strategy)
            matrix, labels = matrices[strategy, wx]
            model = candidate(family)
            started = perf_counter()
            model.fit(matrix, labels)
            cache[key, train_end] = model
            timing.append({"target": target, "fold": fold, "model": key,
                           "train_end": train_end, "rows": len(labels), "seconds": perf_counter() - started})
        for part, rows in origins.items():
            paths[part][key] = predict_paths(cache[key, train_end], strategy, history[part], times[rows],
                                             weather[rows] if wx else None)
    return paths


def add_model_combinations(paths, actual):
    selection = paths["select"]
    ranks = sorted(selection, key=lambda key: _mae(actual["select"], selection[key]))
    components = ranks[:3]
    inverse = np.asarray([1 / max(_mae(actual["select"], selection[key]), 1e-6) ** 2 for key in components])
    weights = inverse / inverse.sum()
    chosen_by_lead = [min(ranks, key=lambda key: _mae(actual["select"][:, col], selection[key][:, col]))
                      for col in range(24)]
    error = actual["select"] - selection[ranks[0]]
    shift = .5 * np.nanmedian(error, axis=0)
    for pool in paths.values():
        pool["validation_ensemble"] = sum(weight * pool[key] for weight, key in zip(weights, components))
        pool["lead_specific"] = np.column_stack([pool[key][:, col] for col, key in enumerate(chosen_by_lead)])
        pool["residual_correction"] = np.maximum(0, pool[ranks[0]] + shift)
    return ranks[0]


def report_point(target, fold, origins, times, actual, paths, selected):
    target_positions = origins[:, None] + np.arange(1, 25)
    hours = times[target_positions.ravel()]
    months = hours.month.to_numpy().reshape(actual.shape)
    weekdays = hours.day_of_week.to_numpy().reshape(actual.shape)
    season = months % 12 // 3
    peak_threshold = selected["peak_threshold"]
    masks = {"all": np.ones(actual.shape, dtype=bool), "weekday": weekdays < 5, "weekend": weekdays >= 5,
             "peak": actual >= peak_threshold}
    masks.update({name: season == code for code, name in enumerate(("DJF", "MAM", "JJA", "SON"))})
    rows = []
    for model, predicted in paths.items():
        for label, mask in masks.items():
            rows.append({"target": target, "fold": fold, "model": model, "segment": label, "lead": "all",
                         **error_metrics(actual[mask], predicted[mask])})
        for lead in HORIZONS:
            rows.append({"target": target, "fold": fold, "model": model, "segment": "all", "lead": str(lead),
                         **error_metrics(actual[:, lead - 1], predicted[:, lead - 1])})
    return rows


def choose_profile(values, origin, validation, test, target, fold):
    rows = []
    for age in AGES:
        age_hours = age * 24
        alternatives = estimate_profiles(values, origin, origin - age_hours)
        validation_candidates = {name: path[:len(validation)] for name, path in alternatives.items()}
        common = np.isfinite(validation) & np.logical_and.reduce([np.isfinite(path) for path in validation_candidates.values()])
        best = min(PROFILE_METHODS, key=lambda name: _mae(validation[common], validation_candidates[name][common]))
        test_paths = {name: path[len(validation):] for name, path in alternatives.items()}
        common = np.isfinite(test) & np.logical_and.reduce([np.isfinite(path) for path in test_paths.values()])
        for name, path in test_paths.items():
            rows.append({"fold": fold, "target": target, "age_days": age, "profile": name, "selected": name == best,
                         "eligible": int(np.isfinite(test).sum()), "available": int((np.isfinite(test) & np.isfinite(path)).sum()),
                         **error_metrics(test[common], path[common])})
    return rows


def run() -> None:
    import warnings

    warnings.filterwarnings("ignore", message="X does not have valid feature names, but LGBMRegressor")
    started = perf_counter()
    frame = load_hourly()
    times = frame.index
    seasons = times.month.to_numpy() % 12 // 3
    weather = weather_at(frame, times)
    scheme = folds(len(frame))
    interval_rows, point_rows, profile_rows, timing, decisions = [], [], [], [], []
    for target in TARGETS:
        values = frame[target].to_numpy()
        cache = {}
        for bounds in scheme:
            fold, train_end = bounds["fold"], bounds["fit_end"]
            LOG.info("nested_validation target=%s fold=%s", target, fold)
            origin = partition_origins(bounds, values)
            actual = {name: values[rows[:, None] + np.arange(1, 25)] for name, rows in origin.items()}
            paths = train_predictions(values, times, weather, origin, train_end, OLD + NEW, cache, timing, target, fold)
            reference = [*BASELINES, *[model_key(*spec) for spec in OLD]]
            legacy = min(reference, key=lambda key: _mae(actual["select"], paths["select"][key]))
            add_model_combinations(paths, actual)
            best = min(paths["select"], key=lambda key: _mae(actual["select"], paths["select"][key]))
            selected = best if _mae(actual["select"], paths["select"][best]) < .985 * _mae(actual["select"], paths["select"][legacy]) else legacy
            # Same later validation and assessment clocks as expanding fits,
            # with the original training prefix frozen for the fixed-fit comparator.
            fixed = train_predictions(values, times, weather, origin, scheme[0]["fit_end"], OLD, cache, timing, target, fold)
            fixed_best = min(fixed["select"], key=lambda key: _mae(actual["select"], fixed["select"][key]))
            peak = float(np.nanquantile(values[:train_end], .90))
            comparisons = {**paths["test"], "v2_recipe": paths["test"][legacy],
                           "v21_policy": paths["test"][selected], "fixed_fit": fixed["test"][fixed_best]}
            point_rows += report_point(target, fold, origin["test"], times, actual["test"], comparisons, {"peak_threshold": peak})

            # Method selection uses the latter half of the inner calibration
            # block. The outer test remains excluded from all method choices.
            cal_points = paths["calibrate"][selected]
            cal_error = actual["calibrate"] - cal_points
            cut = len(cal_error) // 2
            cal_seasons, test_seasons = seasons[origin["calibrate"]], seasons[origin["test"]]
            probe_stats = {}
            for method in METHODS:
                scores = []
                for level in LEVELS:
                    lower, upper = evaluate_intervals(cal_error[:cut], cal_seasons[:cut],
                                                       actual["calibrate"][cut:], cal_points[cut:], cal_seasons[cut:], level, method)
                    scores.append(interval_statistics(actual["calibrate"][cut:], lower, upper, level))
                # Skip methods with insufficient availability in the probe.
                if all(row["samples"] >= .95 * row["eligible"] for row in scores):
                    probe_stats[method] = sum(row["interval_score"] for row in scores)
            interval_method = min(probe_stats, key=probe_stats.get) if probe_stats else "symmetric"
            decisions.append({"fold": fold, "target": target, "v2_recipe": legacy, "v21": selected,
                              "fixed_fit": fixed_best, "interval": interval_method, "percentile_90_fit": peak,
                              "interval_inner_scores": probe_stats})
            for method in METHODS + ("nested_choice", "v2_recipe_symmetric"):
                v2 = method == "v2_recipe_symmetric"
                active = "symmetric" if v2 else interval_method if method == "nested_choice" else method
                test_point = paths["test"][legacy if v2 else selected]
                errors = actual["calibrate"] - paths["calibrate"][legacy] if v2 else cal_error
                for level in LEVELS:
                    lower, upper = evaluate_intervals(errors, cal_seasons, actual["test"], test_point, test_seasons, level, active)
                    for lead in range(24):
                        interval_rows.append({"target": target, "fold": fold, "method": method, "nominal_pct": round(level * 100),
                                              "lead": lead + 1, **interval_statistics(actual["test"][:, lead], lower[:, lead], upper[:, lead], level)})
            # Estimated forecasts must also be scored on origins without a
            # recent demand reading. Neither mask uses realized origin demand.
            est_select = np.arange(train_end - 1, bounds["selection_end"] - 24, 25)
            est_test = np.arange(bounds["calibration_end"] - 1, bounds["test_end"] - 24, 25)
            labels = lambda rows: values[rows[:, None] + np.arange(1, 25)]
            profile_rows += choose_profile(values, np.concatenate((est_select, est_test)), labels(est_select), labels(est_test), target, fold)
    for name, rows in (("point", point_rows), ("intervals", interval_rows), ("profiles", profile_rows), ("training", timing)):
        pd.DataFrame(rows).to_csv(REPORTS / f"v21_{name}.csv", index=False, float_format="%.6f")
    payload = {"folds": [{key: str(times[index - 1]) if key != "fold" else index for key, index in fold.items()}
                         for fold in scheme], "decisions": decisions, "elapsed_seconds": round(perf_counter() - started, 2)}
    (REPORTS / "v21_validation.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    with threadpool_limits(limits=2):
        run()
