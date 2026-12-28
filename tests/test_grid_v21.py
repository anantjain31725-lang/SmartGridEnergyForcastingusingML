from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import pytest
import requests

from src.grid_config import LiveGrid
from src.grid_data import HOUR, TARGETS, TIME, load_hourly, normalize_hourly
from src.grid_explain import explain
from src.grid_forecast import ARTIFACT_PATH, default_historical_origin, forecast, load_bundle
from src.grid_interval_bank import historical_offsets
from src.grid_intervals import evaluate_intervals, interval_statistics
from src.grid_profiles import estimate_profiles
from src.grid_provider import VerifiedCsvProvider
from src.grid_storage import GridStore
from src.grid_weather import _request, cached_weather
from src.scenarios import PRESETS
from src.validate_v21 import folds, partition_origins


@pytest.fixture(scope="module")
def shared_archive():
    return load_hourly(), load_bundle()


def test_interval_methods_observe_residuals_sequentially():
    calibrate = np.arange(60.)[:, None] * np.ones((1, 24))
    groups = np.zeros(60, dtype=int)
    actual = np.array([10., 1000., 1000.])[:, None] * np.ones((1, 24))
    point = np.full((3, 24), 100.)
    future = actual.copy()
    future[1:] = 5000
    for method in ("symmetric", "asymmetric", "rolling", "seasonal", "adaptive"):
        low, high = evaluate_intervals(calibrate, groups, actual, point, groups[:3], .90, method)
        changed = evaluate_intervals(calibrate, groups, future, point, groups[:3], .90, method)
        np.testing.assert_array_equal(low[:2], changed[0][:2])
        np.testing.assert_array_equal(high[:2], changed[1][:2])
        stats = interval_statistics(actual, low, high, .90)
        assert stats["samples"] == 72 and stats["eligible"] == 72
        assert stats["interval_score"] >= stats["mean_width"]


def test_nested_folds_do_not_cross_partition_outcomes():
    values = np.ones(34561)
    previous_outer_end = None
    for fold in folds(len(values)):
        partitions = partition_origins(fold, values)
        boundaries = (fold["fit_end"], fold["selection_end"], fold["calibration_end"], fold["test_end"])
        for origins, left, right in zip(partitions.values(), boundaries, boundaries[1:]):
            assert origins[0] + 1 == left
            assert origins[-1] + 24 < right
            assert (np.diff(origins) == 25).all()
        if previous_outer_end is not None:
            assert previous_outer_end == fold["calibration_end"]
        previous_outer_end = fold["test_end"]


def test_bank_has_no_future_information(shared_archive):
    _, bundle = shared_archive
    bank = bundle["interval_bank"]
    origin = bundle["calibrated_at"] + 75 * HOUR
    revised = bank.copy()
    revised["errors"] = bank["errors"].copy()
    unobserved = bank["origins"] + np.timedelta64(24, "h") > origin.to_datetime64()
    revised["errors"][:, unobserved, :] = 9000
    for target in TARGETS:
        expected = historical_offsets(bank, bundle["version"], target, origin, 90)
        got = historical_offsets(revised, bundle["version"], target, origin, 90)
        np.testing.assert_array_equal(got, expected)


def test_estimation_never_reads_after_data_cutoff():
    values = np.arange(24_000, dtype=float)
    origin, cutoff = np.array([22_000]), np.array([19_000])
    expected = estimate_profiles(values, origin, cutoff)
    revised = values.copy()
    revised[cutoff[0] + 1:] = 1_000_000
    actual = estimate_profiles(revised, origin, cutoff)
    for method, estimates in expected.items():
        assert np.isfinite(estimates).all()
        np.testing.assert_array_equal(estimates, actual[method])


def test_shapley_effects_reconstruct_historical_point_forecast(shared_archive):
    archive, bundle = shared_archive
    origin = default_historical_origin(archive, bundle)
    forecasted = forecast(archive, bundle, mode="historical", origin=origin)
    for target in (TARGETS[0], TARGETS[-1]):
        result = explain(archive, bundle, target, pd.DatetimeIndex([origin]))
        reconstructed = result.drop(columns=["origin", "lead", "Forecast"]).sum(axis=1)
        np.testing.assert_allclose(reconstructed, result["Forecast"], atol=1e-9)
        np.testing.assert_allclose(result["Forecast"], forecasted.points[target], atol=1e-9)
    assert "Weather" in result


def test_integrity_rejects_tampering_before_deserialization(tmp_path, monkeypatch):
    path = tmp_path / "grid.joblib"
    path.write_bytes(b"not a trusted pickle")
    path.with_suffix(".sha256").write_bytes(ARTIFACT_PATH.with_suffix(".sha256").read_bytes())

    def unexpected(*args):
        raise AssertionError("Unverified artifact was deserialized.")

    monkeypatch.setattr("src.grid_forecast.joblib.load", unexpected)
    with pytest.raises(ValueError, match="integrity"):
        load_bundle(path)


def test_saving_run_is_idempotent_and_verified_provider_respects_as_of(shared_archive, tmp_path):
    archive, bundle = shared_archive
    path = tmp_path / "grid.sqlite"
    now = pd.Timestamp("2026-08-01T10:12:00Z")
    grid = LiveGrid("UTC", 1., 2., "example verified source")
    run = forecast(archive, bundle, mode="estimated", now=now)
    with ThreadPoolExecutor(max_workers=3) as workers:
        ids = list(workers.map(lambda _: GridStore(path).record(run), range(5)))
    assert len(set(ids)) == 1
    store = GridStore(path)
    assert len(store.runs()) == 1
    reading = pd.DataFrame([{TIME: "2026-08-01T10:00:00Z", **{target: 500 for target in TARGETS}}])
    store.enter_actuals(reading, source=grid.provenance, now=now + HOUR)
    provider = VerifiedCsvProvider(store)
    assert provider.recent(grid, as_of=now).empty
    assert len(provider.recent(grid, as_of=now + HOUR)) == 1


def test_freshness_limit_and_mixed_clock_phase(shared_archive):
    archive, bundle = shared_archive
    grid = LiveGrid("UTC", 1., 2., "example", max_demand_age_minutes=10)
    now = pd.Timestamp("2026-08-01T10:12:00Z")
    rows = pd.DataFrame([{TIME: "2026-08-01T10:00:00Z", **{target: 500 for target in TARGETS}}])
    run = forecast(archive, bundle, mode="live", now=now, grid=grid, observed=rows)
    assert run.metadata["mode"] == "estimated"
    assert "freshness" in run.metadata["warnings"][0]
    # Lord Howe moves the local clock by 30 minutes at DST boundaries,
    # yielding intervals on two distinct UTC phases.
    stamps = ["2024-10-06T01:00:00+10:30", "2024-10-06T03:00:00+11:00"]
    mixed = pd.DataFrame({TIME: stamps, **{target: 500 for target in TARGETS}})
    with pytest.raises(ValueError, match="phase"):
        normalize_hourly(mixed, timezone="Australia/Lord_Howe")


def test_weather_cache_and_bounded_retry(monkeypatch):
    calls = []
    grid = LiveGrid("UTC", 1., 2., "example")
    stamps = pd.date_range("2026-09-01T00:00:00Z", periods=24, freq="h")

    def low_level(grid, requested):
        calls.append(grid.latitude)
        return pd.DataFrame(PRESETS["Typical Day"], index=requested)

    monkeypatch.setattr("src.grid_weather.fetch_weather", low_level)
    first = cached_weather(grid, stamps)
    first.iloc[0, 0] = -1000
    cached = cached_weather(grid, stamps)
    assert calls == [1.]
    assert cached.iloc[0, 0] > 0 and cached.attrs["retrieved_at"]

    def timeout(*args, **kwargs):
        calls.append("retry")
        raise requests.Timeout()

    monkeypatch.setattr(requests, "get", timeout)
    with pytest.raises(requests.Timeout):
        _request({})
    assert calls.count("retry") == 2
