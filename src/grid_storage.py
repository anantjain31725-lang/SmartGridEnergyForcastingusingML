"""SQLite persistence for observed demand and issued forecast runs."""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
from uuid import NAMESPACE_URL, uuid5
from threading import Lock

import numpy as np
import pandas as pd

from .grid_data import TARGETS, TIME, validate_hour
from .grid_forecast import Forecast

SCHEMA = """
CREATE TABLE IF NOT EXISTS actuals (
    timestamp TEXT PRIMARY KEY,
    zone1 REAL NOT NULL CHECK(zone1 >= 0),
    zone2 REAL NOT NULL CHECK(zone2 >= 0),
    zone3 REAL NOT NULL CHECK(zone3 >= 0),
    total REAL NOT NULL CHECK(total >= 0),
    source TEXT,
    recorded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS forecast_runs (
    id TEXT PRIMARY KEY,
    generated_at TEXT NOT NULL,
    mode TEXT NOT NULL,
    model_version TEXT NOT NULL,
    metadata TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS forecast_points (
    run_id TEXT NOT NULL REFERENCES forecast_runs(id),
    timestamp TEXT NOT NULL,
    target TEXT NOT NULL,
    lead INTEGER NOT NULL CHECK(lead BETWEEN 1 AND 24),
    point REAL NOT NULL CHECK(point >= 0),
    lower REAL,
    upper REAL,
    PRIMARY KEY (run_id, timestamp, target)
);
CREATE INDEX IF NOT EXISTS forecast_matches ON forecast_points(timestamp, target);
"""
_INIT_LOCK = Lock()
SCHEMA_VERSION = 1


def _utc_key(stamp: pd.Timestamp) -> str:
    # Fixed precision keeps text ordering consistent for timestamp comparisons.
    return stamp.tz_convert("UTC").isoformat(timespec="microseconds")


class GridStore:
    """Use one connection per transaction and keep batch writes atomic."""

    def __init__(self, path: Path, *, readonly: bool = False, sandbox: bool = False) -> None:
        self.path = path.expanduser().resolve()
        self.readonly = readonly
        self.sandbox = sandbox
        if not readonly:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with _INIT_LOCK, self.connection(write=True) as connection:
                version = connection.execute("PRAGMA user_version").fetchone()[0]
                if version > SCHEMA_VERSION:
                    raise ValueError("The observations database needs a newer application release.")
                if version == 0:
                    connection.execute("PRAGMA journal_mode=WAL")
                    connection.executescript(f"""
                    BEGIN IMMEDIATE;
                    {SCHEMA}
                    CREATE INDEX IF NOT EXISTS actuals_source_recorded ON actuals(source, recorded_at, timestamp);
                    CREATE INDEX IF NOT EXISTS forecast_runs_generated ON forecast_runs(generated_at);
                    PRAGMA user_version={SCHEMA_VERSION};
                    COMMIT;
                    """)

    @contextmanager
    def connection(self, *, write: bool = False):
        if write and self.readonly:
            raise PermissionError("Storage writes are disabled for this deployment.")
        address = f"{self.path.as_uri()}?mode=ro" if self.readonly else str(self.path)
        connection = sqlite3.connect(address, timeout=5, uri=self.readonly)
        try:
            connection.execute("PRAGMA foreign_keys=ON")
            if write and self.sandbox:
                connection.execute("PRAGMA max_page_count=2048")
            with connection:
                yield connection
        finally:
            connection.close()

    def enter_actuals(self, rows: pd.DataFrame, *, timezone: str = "UTC",
                      source: str | None = None, replace: bool = False,
                      now: pd.Timestamp | None = None) -> int:
        """Validate a batch before applying inserts or explicit corrections."""
        if not {TIME, *TARGETS}.issubset(rows.columns) or not 1 <= len(rows) <= 10_000:
            raise ValueError("Supply 1–10,000 rows with Datetime and all four demand columns.")
        now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now).tz_convert("UTC")
        values = rows.loc[:, list(TARGETS)].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
        if not (np.isfinite(values) & (values >= 0)).all():
            raise ValueError("Each demand value must be finite and non-negative.")
        timestamps = []
        for value in rows[TIME]:
            stamp = pd.Timestamp(value)
            if pd.isna(stamp) or stamp.tzinfo is None:
                raise ValueError("Each observation requires an explicit timezone offset.")
            stamp = validate_hour(stamp.tz_convert(timezone), utc=True)
            if stamp > now:
                raise ValueError("Actual demand cannot be recorded for a future hour.")
            timestamps.append(_utc_key(stamp))
        if len(set(timestamps)) != len(timestamps):
            raise ValueError("The batch contains duplicate timestamps after UTC normalization.")
        records = [(stamp, *row, source, _utc_key(now)) for stamp, row in zip(timestamps, values)]
        policy = """
            ON CONFLICT(timestamp) DO UPDATE SET zone1=excluded.zone1, zone2=excluded.zone2,
                zone3=excluded.zone3, total=excluded.total, source=excluded.source,
                recorded_at=excluded.recorded_at
        """ if replace else "ON CONFLICT(timestamp) DO NOTHING"
        with self.connection(write=True) as connection:
            before = connection.total_changes
            connection.executemany(f"INSERT INTO actuals VALUES (?, ?, ?, ?, ?, ?, ?) {policy}", records)
            return connection.total_changes - before

    def actuals(self, *, source: str | None = None, since: pd.Timestamp | None = None,
                as_of: pd.Timestamp | None = None) -> pd.DataFrame:
        """Read observations newest first, scoped to a source for live initialization."""
        query = 'SELECT timestamp AS Datetime, zone1 AS demand_zone_1_mw, zone2 AS demand_zone_2_mw, zone3 AS demand_zone_3_mw, total AS "Power demand", source, recorded_at FROM actuals'
        conditions, params = [], []
        if source is not None:
            conditions.append("source = ?")
            params.append(source)
        if since is not None:
            conditions.append("timestamp >= ?")
            params.append(_utc_key(since))
        if as_of is not None:
            conditions.append("timestamp <= ? AND recorded_at <= ?")
            params.extend((_utc_key(as_of), _utc_key(as_of)))
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        with self.connection() as connection:
            frame = pd.read_sql_query(query + " ORDER BY timestamp DESC LIMIT 10000", connection, params=params)
        frame[TIME] = pd.to_datetime(frame[TIME], utc=True)
        return frame

    def record(self, run: Forecast) -> str:
        """Archive a forecast and its issued points in one transaction."""
        meta = run.metadata
        metadata = json.dumps(meta, allow_nan=False, sort_keys=True)
        run_id = uuid5(NAMESPACE_URL, f"{metadata}\n{run.points.to_csv()}").hex
        rows = []
        for stamp, row in run.points.iterrows():
            key = _utc_key(stamp) if stamp.tzinfo else stamp.isoformat()
            if meta["mode"] != "historical" and key <= _utc_key(pd.Timestamp(meta["generated_at"])):
                raise ValueError("A stored current forecast must be issued before its target timestamp.")
            for target in TARGETS:
                if np.isfinite(row[target]):
                    low, high = row[f"{target}_lower"], row[f"{target}_upper"]
                    rows.append((run_id, key, target, int(row["lead"]), float(row[target]),
                                 float(low) if np.isfinite(low) else None, float(high) if np.isfinite(high) else None))
        if not rows:
            raise ValueError("The forecast contains no valid points to store.")
        with self.connection(write=True) as connection:
            inserted = connection.execute("INSERT INTO forecast_runs VALUES (?, ?, ?, ?, ?) ON CONFLICT(id) DO NOTHING",
                                          (run_id, _utc_key(pd.Timestamp(meta["generated_at"])), meta["mode"],
                                           meta["model_version"], metadata))
            if inserted.rowcount:
                connection.executemany("INSERT INTO forecast_points VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
        return run_id

    def runs(self) -> pd.DataFrame:
        """Return recent saved forecast metadata for audit and export."""
        with self.connection() as connection:
            return pd.read_sql_query("SELECT * FROM forecast_runs ORDER BY generated_at DESC LIMIT 1000", connection)

    def comparisons(self) -> pd.DataFrame:
        """Match the latest pre-target forecast per mode and model version to measured values."""
        sql = """
        WITH matched AS (
            SELECT p.timestamp, p.target, p.point, p.lower, p.upper, p.lead,
                   r.generated_at, r.mode, r.model_version,
                   CASE p.target WHEN 'demand_zone_1_mw' THEN a.zone1
                                 WHEN 'demand_zone_2_mw' THEN a.zone2
                                 WHEN 'demand_zone_3_mw' THEN a.zone3
                                 ELSE a.total END AS actual,
                   ROW_NUMBER() OVER (PARTITION BY p.timestamp, p.target, r.mode, r.model_version
                                      ORDER BY r.generated_at DESC, r.id DESC) AS rank
            FROM forecast_points p JOIN forecast_runs r ON r.id = p.run_id
            JOIN actuals a ON a.timestamp = p.timestamp
            WHERE r.mode IN ('estimated', 'live') AND r.generated_at < p.timestamp
              AND (r.mode = 'estimated' OR a.source = json_extract(r.metadata, '$.verified_source'))
        )
        SELECT timestamp, target, point, lower, upper, lead, generated_at, mode, model_version, actual,
               point - actual AS error
        FROM matched WHERE rank = 1 ORDER BY timestamp DESC LIMIT 40000
        """
        with self.connection() as connection:
            data = pd.read_sql_query(sql, connection)
        data["timestamp"] = pd.to_datetime(data["timestamp"], utc=True)
        return data.sort_values("timestamp")
