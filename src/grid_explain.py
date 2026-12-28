"""Exact Shapley decomposition over three interpretable feature groups."""
from itertools import combinations
from math import factorial

import numpy as np
import pandas as pd

from .grid_data import HOUR, ROOT, TARGETS
from .grid_features import predict_paths, weather_at

GROUP_COLUMNS = {"Calendar and lead": slice(0, 6), "Demand lags and means": slice(6, 14), "Weather": slice(15, 21)}


class _MaskedPredictor:
    def __init__(self, model, hidden: tuple[str, ...]):
        self.model = model
        self.hidden = hidden

    def predict(self, rows: np.ndarray) -> np.ndarray:
        masked = rows.copy()
        fill = self.model[0].statistics_
        for name in self.hidden:
            columns = GROUP_COLUMNS[name]
            masked[:, columns] = fill[columns]
            if name == "Calendar and lead":
                masked[:, 14] = fill[14]
        return self.model.predict(masked)


def grouped_effects(spec: dict, history: np.ndarray, origins: pd.DatetimeIndex,
                    weather: np.ndarray | None) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray]]:
    """Decompose an entire direct or recursive path around the fitted median reference.

    Lag-group effects include the path changes from feeding earlier affected
    predictions back into the recursive model.
    """
    groups = tuple(GROUP_COLUMNS) if weather is not None else tuple(GROUP_COLUMNS)[:2]
    count = len(groups)
    keys = [frozenset(subset) for size in range(count + 1) for subset in combinations(groups, size)]
    values = {}
    for active in keys:
        hidden = tuple(group for group in groups if group not in active)
        values[active] = predict_paths(_MaskedPredictor(spec["model"], hidden), spec["strategy"], history, origins, weather)
    effects = {}
    for group in groups:
        contributions = [
            factorial(len(active)) * factorial(count - len(active) - 1) / factorial(count)
            * (values[active | {group}] - values[active])
            for active in keys if group not in active
        ]
        effects[group] = np.sum(contributions, axis=0)
    return values[frozenset()], values[frozenset(groups)], effects


def explain(archive: pd.DataFrame, bundle: dict, target: str, origins: pd.DatetimeIndex) -> pd.DataFrame:
    """Explain the shipped historical model at complete, post-selection origins."""
    spec = bundle["targets"][target]
    selected = spec["models"].get(spec["historical"])
    if selected is None:
        raise ValueError("This target uses a persistence rule without a fitted feature model.")
    if (origins < bundle["selected_at"]).any():
        raise ValueError("Choose an origin after the model selection cutoff.")
    positions = archive.index.get_indexer(origins)
    if (positions < 167).any():
        raise ValueError("An explanation requires aligned historical demand.")
    demand = archive[target].to_numpy()
    history = demand[positions[:, None] - np.arange(167, -1, -1)]
    weather = weather_at(archive, origins) if selected["weather"] else None
    if not np.isfinite(history[:, -1]).all() or (weather is not None and not np.isfinite(weather).all()):
        raise ValueError("Select an origin with complete origin demand and required weather.")
    base, point, contributions = grouped_effects(selected, history, origins, weather)
    return pd.DataFrame({"origin": np.repeat(origins, 24), "lead": np.tile(np.arange(1, 25), len(origins)),
                         "Reference": base.ravel(), "Forecast": point.ravel(),
                         **{name: result.ravel() for name, result in contributions.items()}})


def build_report(archive: pd.DataFrame, bundle: dict) -> pd.DataFrame:
    """Summarize absolute effects on a deterministic sample of held-out origins."""
    positions = np.arange(archive.index.get_loc(bundle["calibrated_at"]), len(archive) - 24, 125)
    rows = []
    for target in TARGETS:
        spec = bundle["targets"][target]
        model = spec["models"].get(spec["historical"])
        if model is None:
            continue
        origins = archive.index[positions]
        valid = archive[target].reindex(origins).notna()
        if model["weather"]:
            valid &= np.isfinite(weather_at(archive, origins)).all(axis=1)
        result = explain(archive, bundle, target, origins[valid])
        for group in GROUP_COLUMNS.keys() & set(result.columns):
            for lead, values in result.groupby("lead")[group]:
                rows.append({"target": target, "group": group, "lead": lead, "origins": len(values),
                             "mean_absolute_effect": values.abs().mean(), "mean_signed_effect": values.mean()})
    return pd.DataFrame(rows).sort_values(["target", "group", "lead"])


if __name__ == "__main__":
    from threadpoolctl import threadpool_limits

    from .grid_data import load_hourly
    from .grid_forecast import load_bundle

    with threadpool_limits(limits=2):
        build_report(load_hourly(), load_bundle()).to_csv(
            ROOT / "reports/v21_explainability.csv", index=False, float_format="%.6f")
