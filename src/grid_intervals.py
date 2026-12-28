"""Horizon-specific interval evaluation with chronological outcome availability."""
import math

import numpy as np

METHODS = ("symmetric", "asymmetric", "rolling", "seasonal", "adaptive")
LEVELS = (.80, .90, .95)


def _rank(data: np.ndarray, probability: float) -> float:
    values = np.sort(data[np.isfinite(data)])
    index = math.ceil((len(values) + 1) * probability) - 1
    return float(values[index]) if len(values) >= 20 and 0 <= index < len(values) else np.nan


def interval_offsets(residuals: np.ndarray, alpha: np.ndarray, method: str,
                     past_seasons: np.ndarray, season: int) -> tuple[np.ndarray, np.ndarray]:
    """Return additive tail offsets from observed demand minus point residuals."""
    if method == "rolling" or method == "adaptive":
        residuals = residuals[-112:]
    if method == "seasonal":
        matches = past_seasons == season
        small = np.isfinite(residuals[matches]).sum(axis=0) < 40
        residuals = np.where(matches[:, None] | small, residuals, np.nan)
    if method == "asymmetric":
        lower = np.array([_rank(-column, 1 - rate / 2) for column, rate in zip(residuals.T, alpha)])
        upper = np.array([_rank(column, 1 - rate / 2) for column, rate in zip(residuals.T, alpha)])
        # Split tails may need more samples, especially at nominal 95%. Use
        # the finite symmetric rank if a tail cannot be estimated.
        fallback = np.asarray([_rank(np.abs(col), 1 - rate) for col, rate in zip(residuals.T, alpha)])
        return -np.where(np.isfinite(lower), lower, fallback), np.where(np.isfinite(upper), upper, fallback)
    radii = np.asarray([_rank(np.abs(col), 1 - rate) for col, rate in zip(residuals.T, alpha)])
    return -radii, radii


def evaluate_intervals(calibration: np.ndarray, cal_season: np.ndarray, actual: np.ndarray,
                       point: np.ndarray, season: np.ndarray, level: float, method: str
                       ) -> tuple[np.ndarray, np.ndarray]:
    """Replay sequential origins at least 24 hours apart, updating only after outcomes."""
    if method not in METHODS or level not in LEVELS:
        raise ValueError("Unsupported interval protocol.")
    shape = point.shape
    lower, upper = np.full(shape, np.nan), np.full(shape, np.nan)
    nominal = round(1 - level, 8)
    alpha = np.full(shape[1], nominal)
    residuals, seasons = calibration.copy(), cal_season.copy()
    fixed = interval_offsets(residuals, alpha, method, seasons, 0) if method in ("symmetric", "asymmetric") else None
    for index in range(len(point)):
        offsets = fixed if fixed is not None else interval_offsets(residuals, alpha, method, seasons, int(season[index]))
        # Negative support is excluded. Preserve ordered endpoints if a
        # strongly biased asymmetric residual predicts a band below zero.
        lower[index], upper[index] = np.maximum(0, point[index] + offsets[0]), np.maximum(0, point[index] + offsets[1])
        if method == "adaptive":
            eligible = np.isfinite(actual[index]) & np.isfinite(lower[index]) & np.isfinite(upper[index])
            miss = (actual[index] < lower[index]) | (actual[index] > upper[index])
            # Keep the largest quantile estimable with the available sample.
            minimum = np.maximum(.01, 1 / (np.isfinite(residuals[-112:]).sum(axis=0) + 1))
            alpha = np.where(eligible, np.clip(alpha + .015 * (nominal - miss), minimum, .40), alpha)
        if method in ("rolling", "seasonal", "adaptive"):
            residuals = np.vstack((residuals, actual[index] - point[index]))
            seasons = np.append(seasons, season[index])
    return lower, upper


def interval_statistics(actual: np.ndarray, low: np.ndarray, high: np.ndarray, level: float) -> dict:
    """Report availability, coverage, width and proper interval score."""
    finite = np.isfinite(actual)
    valid = finite & np.isfinite(low) & np.isfinite(high)
    actual, low, high = actual[valid], low[valid], high[valid]
    if not len(actual):
        return {"samples": 0, "eligible": int(finite.sum())}
    width = high - low
    score = width + (2 / (1 - level)) * (np.maximum(low - actual, 0) + np.maximum(actual - high, 0))
    return {"samples": len(actual), "eligible": int(finite.sum()),
            "covered": int(((actual >= low) & (actual <= high)).sum()),
            "coverage_pct": float(100 * ((actual >= low) & (actual <= high)).mean()),
            "mean_width": float(width.mean()), "interval_score": float(score.mean())}
