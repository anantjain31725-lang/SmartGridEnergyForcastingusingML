import numpy as np
import pandas as pd
import pytest
import requests

from src.grid_config import LiveGrid
from src.grid_data import HOUR, ROOT, TARGETS, TIME, WEATHER, load_hourly, normalize_hourly, prepare_hourly
from src.grid_features import feature_matrix, predict_paths, seasonal_profile
from src.grid_forecast import default_historical_origin, forecast, load_bundle, simulate_weather
from src.grid_reliability import calibrate, error_metrics, prediction_bounds
from src.grid_storage import GridStore
from src.grid_weather import FIELDS, fetch_weather
from src.scenarios import PRESETS


@pytest.fixture(scope="module")
def archived():
    return load_hourly(), load_bundle()


def test_hourly_interval_ends_and_gaps(tmp_path):
    index = pd.date_range("2024-01-01", periods=36, freq="5min").delete(13)
    raw = pd.DataFrame({"datetime": index, **{target: 120 for target in TARGETS},
                        **PRESETS["Typical Day"]})
    raw.loc[raw.index[:12], "wdir"] = [350, 10] * 6
    raw_path, out = tmp_path / "raw.csv", tmp_path / "out.csv.gz"
    raw.to_csv(raw_path, index=False)
    quality = prepare_hourly(raw_path, out, tmp_path / "quality.json")
    hourly = load_hourly(out)
    assert hourly.index[0] == pd.Timestamp("2024-01-01 01:00")
    assert hourly[TARGETS[-1]].iloc[0] == 120
    assert np.isnan(hourly[TARGETS[-1]].iloc[1])
    assert hourly["wdir"].iloc[0] % 360 == pytest.approx(0)
    assert quality["incomplete_hours"] == 1
    assert normalize_hourly(hourly.iloc[[0, 2]]).iloc[1].isna().all()
    with pytest.raises(ValueError, match="Duplicate"):
        normalize_hourly(pd.concat([hourly, hourly.iloc[:1]]))


def test_lag_alignment_recursive_and_direct():
    class LastValuePlusOne:
        def predict(self, features):
            return features[:, 6] + 1

    origin = pd.DatetimeIndex(["2024-01-01"])
    history = np.arange(168, dtype=float)[None, :]
    history[0, -2] = np.nan
    x = feature_matrix(history, origin + 6 * HOUR, 6)
    assert x[0, 6] == 167
    assert np.isnan(x[0, 7])
    assert x[0, 10] == 149
    assert x[0, 11] == 5
    np.testing.assert_equal(predict_paths(LastValuePlusOne(), "recursive", history, origin)[0], np.arange(168, 192))
    np.testing.assert_equal(predict_paths(LastValuePlusOne(), "direct", history, origin)[0], np.repeat(168, 24))
    class FirstWeatherField:
        def predict(self, features):
            return features[:, -6]

    varying = np.repeat(np.arange(24)[None, :, None], 6, axis=2)
    np.testing.assert_equal(predict_paths(FirstWeatherField(), "direct", history, origin, varying)[0], np.arange(24))
    np.testing.assert_equal(predict_paths(FirstWeatherField(), "recursive", history, origin, varying)[0], np.arange(24))
    profile = seasonal_profile(np.arange(1344, dtype=float)[None, :], np.array([1, 24, 169]))
    assert profile[0, 1] - profile[0, 0] == 23
    assert profile[0, 0] == profile[0, 2]


def test_residual_calibration_and_zero_demand():
    actual = np.column_stack([np.arange(1., 21), 2 * np.arange(1., 21)])
    radii = calibrate(actual, np.zeros_like(actual))
    assert radii[90] == [19, 38]
    assert radii[95] == [20, 40]
    assert calibrate(actual[:19], np.zeros_like(actual[:19]))[90] == [None, None]
    lower, upper = prediction_bounds(np.array([2, 3]), [1, 6])
    np.testing.assert_equal(lower, [1, 0])
    np.testing.assert_equal(upper, [3, 9])
    scores = error_metrics(np.array([0, 8]), np.array([2, 10]))
    assert scores["mape_pct"] == 25
    assert scores["wape_pct"] == 50
    assert scores["bias"] == 2


def test_historical_future_inputs_cannot_leak(archived):
    archive, bundle = archived
    origin = default_historical_origin(archive, bundle)
    expected = forecast(archive, bundle, mode="historical", origin=origin)
    changed = archive.copy()
    changed.loc[origin + HOUR:, [*TARGETS, *WEATHER]] = 0
    actual = forecast(changed, bundle, mode="historical", origin=origin)
    pd.testing.assert_frame_equal(actual.points, expected.points)
    assert list(actual.points["lead"]) == list(range(1, 25))
    assert actual.points.index[0] == origin + HOUR
    assert actual.metadata["uncertainty"] == "available"
    early = forecast(archive, bundle, mode="historical", origin=bundle["fit_end"])
    assert early.metadata["fallback"] and early.metadata["uncertainty"] == "unavailable"


def test_scenario_shares_origin_and_reference(archived):
    archive, bundle = archived
    origin = default_historical_origin(archive, bundle)
    weather = archive.loc[origin, list(WEATHER)].to_dict()
    result, _ = simulate_weather(archive, bundle, origin, TARGETS[-1], weather)
    assert (result["Difference"] == 0).all()
    with pytest.raises(ValueError, match="physical"):
        simulate_weather(archive, bundle, origin, TARGETS[-1], {**weather, "rhum": 120})


def test_live_stale_estimated_and_weather_failure(archived, monkeypatch):
    archive, bundle = archived
    grid = LiveGrid("Asia/Kolkata", 28.5, 77.2, "test source")
    now = pd.Timestamp("2026-11-01T08:50:00Z")
    stamps = pd.date_range(end="2026-11-01T08:30:00Z", periods=175, freq="h")
    observed = pd.DataFrame({TIME: stamps, **{target: 1000. for target in TARGETS}})
    monkeypatch.setattr("src.grid_forecast.fetch_weather",
                        lambda grid, times: pd.DataFrame(PRESETS["Typical Day"], index=times))
    live = forecast(archive, bundle, now=now, mode="live", grid=grid, observed=observed)
    assert live.metadata["mode"] == "live"
    assert live.points.index[0] == stamps[-1] + HOUR
    assert live.metadata["uncertainty"] == "unavailable"
    experimental = forecast(archive, bundle, now=now, mode="live", observed=observed,
                            grid=LiveGrid(grid.timezone, grid.latitude, grid.longitude, grid.provenance, True))
    assert experimental.metadata["methods"][TARGETS[-1]].endswith("_weather")
    stale = forecast(archive, bundle, now=now, mode="live", grid=grid, observed=observed.iloc[:-1])
    assert stale.metadata["mode"] == "estimated" and stale.metadata["fallback"]
    assert "No complete verified readings" in stale.metadata["warnings"][0]
    assert stale.points[list(TARGETS)].notna().sum().min() >= 18

    def fail(grid, times):
        raise requests.Timeout()

    monkeypatch.setattr("src.grid_forecast.fetch_weather", fail)
    fallback = forecast(archive, bundle, now=now, mode="live", grid=grid, observed=observed)
    assert fallback.metadata["mode"] == "live" and fallback.metadata["fallback"]
    assert (fallback.points[list(TARGETS)] == 1000).all().all()
    assert fallback.points["temp"].isna().all()


def test_weather_rejects_invalid_values_and_aligns_fractional_timezone(monkeypatch):
    grid = LiveGrid("Asia/Kolkata", 28.5, 77.2, "test")
    requested = pd.date_range("2026-11-01T08:30:00Z", periods=24, freq="h")
    whole = pd.date_range("2026-11-01T08:00:00Z", periods=25, freq="h")
    payload = {"time": [int(stamp.timestamp()) for stamp in whole],
               **{name: [PRESETS["Typical Day"][field]] * 25 for field, name in FIELDS.items()}}
    payload[FIELDS["wdir"]][:2] = [350, 10]

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"hourly": payload}

    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: Response())
    result = fetch_weather(grid, requested)
    assert result.index.equals(requested)
    assert result["wdir"].iloc[0] == 0
    payload[FIELDS["rhum"]][1] = 120
    with pytest.raises(ValueError, match="invalid"):
        fetch_weather(grid, requested)


def test_sqlite_transactions_duplicates_and_actual_join(archived, tmp_path):
    archive, bundle = archived
    store = GridStore(tmp_path / "grid.sqlite")
    now = pd.Timestamp("2026-08-28T10:10:00Z")
    run = forecast(archive, bundle, now=now, mode="estimated")
    run_id = store.record(run)
    assert store.runs().iloc[0]["id"] == run_id
    assert store.comparisons().empty
    stamp = run.points.index[0]
    rows = pd.DataFrame([{TIME: stamp.isoformat(), **{target: 500 for target in TARGETS}}])
    with pytest.raises(ValueError, match="future"):
        store.enter_actuals(rows, now=now)
    with pytest.raises(ValueError, match="duplicate"):
        store.enter_actuals(pd.concat([rows, rows]), now=stamp)
    assert store.enter_actuals(rows, now=stamp) == 1
    assert store.enter_actuals(rows, now=stamp) == 0
    assert store.enter_actuals(rows.assign(**{TARGETS[-1]: 700}), now=stamp, replace=True) == 1
    matches = store.comparisons()
    assert len(matches) == 4
    assert matches.loc[matches["target"] == TARGETS[-1], "actual"].item() == 700
    assert len(GridStore(store.path, readonly=True).actuals()) == 1


def test_dashboard_pages(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("SMARTGRID_DB_PATH", str(tmp_path / "app.sqlite"))
    monkeypatch.setenv("SMARTGRID_READ_ONLY", "1")
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    assert app.metric[0].label == "Peak total demand"
    for page in app.radio(key="workspace").options:
        app.radio(key="workspace").set_value(page).run()
        assert app.title[0].value == page
        assert not app.exception and not app.error
    app.radio(key="workspace").set_value("24-Hour Forecast").run()
    mode = next(widget for widget in app.selectbox if widget.label == "Forecast mode")
    mode.set_value("Estimated demand forecasting").run()
    assert not app.exception and not app.error
