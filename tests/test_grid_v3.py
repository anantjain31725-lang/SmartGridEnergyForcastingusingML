from concurrent.futures import ThreadPoolExecutor
import sqlite3

import numpy as np
import pandas as pd
import pytest

from src.grid_data import ROOT, TARGETS, TIME, load_hourly
from src.grid_forecast import default_historical_origin, forecast, load_bundle
from src.grid_ingest import parse_demand_csv
from src.grid_intelligence import apply_demand_scenario, assess
from src.grid_registry import serving_release
from src.grid_session import dashboard_store
from src.grid_storage import SCHEMA, SCHEMA_VERSION, GridStore


def test_grid_exposure_with_partial_forecast_and_missing_intervals():
    target = TARGETS[-1]
    stamps = pd.date_range("2024-04-01", periods=6, freq="h").delete(2)
    points = pd.DataFrame({target: [80, 100, 85, np.nan, 120],
                           f"{target}_lower": [70, 90, 72, np.nan, 110],
                           f"{target}_upper": [95, 123, 106, np.nan, 126]}, index=stamps)
    result = assess(points, target, threshold=100, ramp_limit=20)
    assert result.peak == 120 and result.peak_at == stamps[-1]
    assert result.exceedance_hours == 2 and result.uncertain_hours == 1
    assert result.first_exceedance == stamps[1]
    assert result.max_rise == 20 and result.max_fall == 0
    assert result.timeline["Ramp"].notna().tolist() == [False, True, False, False, False]
    assert bool(result.timeline["Ramp alert"].iloc[1])
    assert result.timeline["Threshold status"].iloc[-1] == "Lower bound reaches threshold"
    assert assess(points.iloc[[3]], target, threshold=100).exceedance_hours is None
    with pytest.raises(ValueError, match="ordered"):
        assess(points.iloc[::-1], target)


def test_demand_assumptions_preserve_gaps():
    reference = pd.Series([100., np.nan, 50.])
    pd.testing.assert_series_equal(apply_demand_scenario(reference, 20), pd.Series([120., np.nan, 60.]))
    with pytest.raises(ValueError):
        apply_demand_scenario(reference, -101.)


def test_rollback_keeps_points_and_restores_original_bands():
    archive = load_hourly()
    active, previous = load_bundle(release="3.0"), load_bundle(release="2.0-compat")
    origin = default_historical_origin(archive, active)
    new = forecast(archive, active, mode="historical", origin=origin)
    old = forecast(archive, previous, mode="historical", origin=origin)
    pd.testing.assert_frame_equal(new.points[list(TARGETS)], old.points[list(TARGETS)])
    assert new.metadata["serving_release"] == "3.0"
    assert old.metadata["serving_release"] == "2.0-compat"
    assert set(old.metadata["interval_methods"].values()) == {"symmetric"}
    assert "asymmetric" in new.metadata["interval_methods"].values()
    assert (new.points[f"{TARGETS[-1]}_upper"] != old.points[f"{TARGETS[-1]}_upper"]).any()
    with pytest.raises(ValueError):
        serving_release("2.1-lead-policy")


def test_session_isolation_and_legacy_schema_migration(tmp_path, monkeypatch):
    p = tmp_path / "legacy.sqlite"
    with sqlite3.connect(p) as legacy:
        legacy.executescript(SCHEMA)
        legacy.execute("INSERT INTO actuals VALUES ('2024-01-02T01:00:00.000000+00:00', 1, 2, 3, 9, NULL, '2024-01-02T01:00:00.000000+00:00')")
    with ThreadPoolExecutor(max_workers=3) as pool:
        sizes = list(pool.map(lambda _: len(GridStore(p).actuals()), range(4)))
    assert sizes == [1] * 4
    with GridStore(p, readonly=True).connection() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    monkeypatch.delenv("SMARTGRID_READ_ONLY", raising=False)
    monkeypatch.setenv("SMARTGRID_STORAGE_MODE", "session")
    a, b = {}, {}
    assert dashboard_store(a) is None and dashboard_store(b) is None
    s1, s2 = dashboard_store(a, write=True), dashboard_store(b, write=True)
    s1.enter_actuals(pd.DataFrame([{TIME: "2025-04-01T12:00:00Z", **dict.fromkeys(TARGETS, 5)}]))
    assert s1.path != s2.path and dashboard_store(b).actuals().empty
    assert len(dashboard_store(a).actuals()) == 1


def test_upload_discards_supplied_verification_and_rejects_bad_input():
    row = "2024-01-01T01:00:00Z,1,2,3,9,pretend-verified"
    header = ",".join((TIME, *TARGETS, "source"))
    parsed = parse_demand_csv(f"{header}\n{row}\n".encode("utf-8-sig"))
    assert list(parsed.columns) == [TIME, *TARGETS]
    assert parsed.iloc[0][TARGETS[-1]] == 9
    bad = [b"", b"\0not a csv", b"\xff", f"{header},source\n{row},duplicate\n".encode(),
           f"{header}\n{row},extra\n".encode(), f'{header}\n"unterminated\n'.encode()]
    for payload in bad:
        with pytest.raises(ValueError):
            parse_demand_csv(payload)


def test_grid_dashboard_controls(monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("SMARTGRID_READ_ONLY", "1")
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    app.radio[0].set_value("Grid Intelligence").run()
    assert not app.exception and not app.error
    threshold = next(widget for widget in app.number_input if widget.label.startswith("Demand threshold"))
    threshold.set_value(1.).run()
    assert any("First point" in message.value for message in app.warning)
