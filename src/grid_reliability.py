"""Residual calibration and monitoring summaries."""
import math

import numpy as np
import pandas as pd

LEVELS = (.80, .90, .95)


def calibrate(actual: np.ndarray, predicted: np.ndarray) -> dict[int, list[float | None]]:
    """Calibrate absolute residual radii with the finite-sample split conformal rank."""
    radii = {int(level * 100): [] for level in LEVELS}
    for errors in np.abs(actual - predicted).T:
        errors = np.sort(errors[np.isfinite(errors)])
        for level in LEVELS:
            rank = math.ceil((len(errors) + 1) * level)
            radius = float(errors[rank - 1]) if 20 <= len(errors) and rank <= len(errors) else None
            radii[int(level * 100)].append(radius)
    return radii


def prediction_bounds(points: np.ndarray, radii: list[float | None]) -> tuple[np.ndarray, np.ndarray]:
    """Clip lower bounds at the physical non-negative support."""
    radius = np.asarray(radii, dtype=float)
    return np.maximum(0, points - radius), points + radius


def error_metrics(actual: np.ndarray, predicted: np.ndarray) -> dict:
    """Summarize paired values; bias is forecast minus actual."""
    mask = np.isfinite(actual) & np.isfinite(predicted)
    actual, predicted = actual[mask], predicted[mask]
    if not len(actual):
        return {"samples": 0}
    error = predicted - actual
    positive = actual != 0
    actual_sum = np.abs(actual).sum()
    variance = ((actual - actual.mean()) ** 2).sum()
    return {
        "samples": len(actual), "mae": np.abs(error).mean(),
        "rmse": np.sqrt((error ** 2).mean()),
        "r2": 1 - (error ** 2).sum() / variance if variance else np.nan,
        "mape_pct": 100 * np.mean(np.abs(error[positive] / actual[positive])) if positive.any() else np.nan,
        "mape_samples": int(positive.sum()),
        "wape_pct": 100 * np.abs(error).sum() / actual_sum if actual_sum else np.nan,
        "bias": error.mean(),
    }


def monitoring_summary(pairs: pd.DataFrame) -> pd.DataFrame:
    """Report matched forecast errors and compare two fixed-size recent windows."""
    rows = []
    for keys, group in pairs.groupby(["target", "mode", "model_version"]):
        group = group.sort_values("timestamp")
        actual, predicted = group["actual"].to_numpy(), group["point"].to_numpy()
        with_bounds = group.dropna(subset=["lower", "upper"])
        covered = with_bounds["actual"].between(with_bounds["lower"], with_bounds["upper"])
        row = dict(zip(("target", "mode", "model_version"), keys))
        row.update(error_metrics(actual, predicted))
        row["interval_samples"] = len(covered)
        row["coverage_pct"] = 100 * covered.mean() if len(covered) else np.nan
        if len(actual) >= 96:
            tail = group.tail(96).copy()
            tail["bucket"] = (tail["lead"] - 1) // 6
            tail["abs_error"] = (tail["point"] - tail["actual"]).abs()
            before = tail.iloc[:48].groupby("bucket")["abs_error"].agg(["mean", "size"])
            after = tail.iloc[48:].groupby("bucket")["abs_error"].agg(["mean", "size"])
            matched = before.join(after, lsuffix="_past", rsuffix="_now")
            matched = matched[(matched["size_past"] >= 6) & (matched["size_now"] >= 6)]
            if not matched.empty:
                previous, recent = matched["mean_past"].mean(), matched["mean_now"].mean()
                row.update(previous_mae=previous, recent_mae=recent, comparable_lead_buckets=len(matched),
                           drift_alert=bool(recent > 1.5 * previous))
        rows.append(row)
    return pd.DataFrame(rows)
