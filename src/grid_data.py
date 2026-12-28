"""Hourly observation preparation and input contracts."""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW_PATH = ROOT / "data/df_3_zones_final.csv"
HOURLY_PATH = ROOT / "data/processed/grid_hourly_v2.csv.gz"
TIME = "Datetime"
TARGETS = ("demand_zone_1_mw", "demand_zone_2_mw", "demand_zone_3_mw", "Power demand")
LABELS = dict(zip(TARGETS, ("Zone 1", "Zone 2", "Zone 3", "Total")))
WEATHER = ("temp", "dwpt", "rhum", "wdir", "wspd", "pres")
HOUR = pd.Timedelta(hours=1)
WEATHER_LIMITS = dict(zip(WEATHER, ((-20, 60), (-30, 40), (0, 100), (0, 360), (0, 150), (850, 1100))))


def validate_hour(value: object, *, utc: bool) -> pd.Timestamp:
    """Require an hour boundary; operational inputs require an explicit offset."""
    stamp = pd.Timestamp(value)
    if pd.isna(stamp) or stamp.minute or stamp.second or stamp.microsecond or stamp.nanosecond:
        raise ValueError("Use a timestamp on an exact hour boundary.")
    if utc and stamp.tzinfo is None:
        raise ValueError("Supply an explicit timezone offset, such as +00:00.")
    if not utc and stamp.tzinfo is not None:
        raise ValueError("Use the dataset clock for historical timestamps.")
    return stamp.tz_convert("UTC") if utc else stamp


def normalize_hourly(frame: pd.DataFrame, *, timezone: str | None = None) -> pd.DataFrame:
    """Validate timestamps, preserve gaps and mark invalid readings as missing."""
    result = frame.copy()
    missing = set(TARGETS) - set(result.columns)
    if missing:
        raise ValueError(f"Missing demand columns: {sorted(missing)}")
    stamps = result.pop(TIME) if TIME in result else result.index
    if timezone:
        stamps = [pd.Timestamp(value) for value in stamps]
        if any(pd.isna(stamp) or stamp.tzinfo is None for stamp in stamps):
            raise ValueError("Operational timestamps require an explicit timezone offset.")
        stamps = [stamp.tz_convert(timezone) for stamp in stamps]
    index = pd.DatetimeIndex([validate_hour(value, utc=timezone is not None) for value in stamps], name=TIME)
    if index.has_duplicates:
        raise ValueError("Duplicate hourly timestamps are ambiguous.")
    if len(index) and ((index - index[0]) % HOUR != pd.Timedelta(0)).any():
        raise ValueError("Hourly timestamps change phase in UTC. Use a verified fixed-phase hourly feed.")
    result.index = index
    result = result.sort_index()
    if not result.empty:
        result = result.asfreq("h")
    for name in TARGETS:
        values = pd.to_numeric(result[name], errors="coerce")
        result[name] = values.where(np.isfinite(values) & (values >= 0))
    for name in WEATHER_LIMITS.keys() & set(result):
        values = pd.to_numeric(result[name], errors="coerce")
        result[name] = values.where(values.between(*WEATHER_LIMITS[name]))
    return result


def prepare_hourly(raw_path: Path = RAW_PATH, output: Path = HOURLY_PATH,
                   report: Path = ROOT / "reports/v2_data_quality.json") -> dict:
    """Build interval-end hourly means from twelve distinct five-minute observations."""
    import hashlib
    import json

    raw = pd.read_csv(raw_path, usecols=["datetime", *TARGETS, *WEATHER])
    stamps = pd.to_datetime(raw.pop("datetime"), errors="raise")
    if stamps.isna().any() or stamps.dt.tz is not None or (stamps != stamps.dt.floor("5min")).any():
        raise ValueError("Raw timestamps must be valid five-minute readings on the dataset clock.")
    if stamps.duplicated().any():
        raise ValueError("Duplicate raw timestamps require reconciliation before aggregation.")
    raw.index = pd.DatetimeIndex(stamps)
    raw = raw.sort_index()
    for name in (*TARGETS, *WEATHER):
        values = pd.to_numeric(raw[name], errors="coerce")
        valid = values.between(*WEATHER_LIMITS[name]) if name in WEATHER else (values >= 0) & np.isfinite(values)
        raw[name] = values.where(valid)
    grouped = raw.resample("h", label="right", closed="left")
    counts = grouped.count()
    hourly = grouped.mean().where(counts == 12)
    direction = np.deg2rad(raw["wdir"])
    sin_mean = np.sin(direction).resample("h", label="right", closed="left").mean()
    cos_mean = np.cos(direction).resample("h", label="right", closed="left").mean()
    hourly["wdir"] = (np.rad2deg(np.arctan2(sin_mean, cos_mean)) % 360).where(
        (counts["wdir"] == 12) & (np.hypot(sin_mean, cos_mean) > 1e-9)
    )
    hourly.insert(0, "SourceReadings", grouped.size())
    hourly.index.name = TIME
    output.parent.mkdir(parents=True, exist_ok=True)
    hourly.to_csv(output, float_format="%.4f", compression={"method": "gzip", "mtime": 0})
    discrepancy = (hourly[TARGETS[-1]] - hourly[list(TARGETS[:3])].sum(axis=1, min_count=3)).dropna()
    with raw_path.open("rb") as handle:
        fingerprint = hashlib.file_digest(handle, "sha256").hexdigest()
    summary = {
        "raw_rows": len(raw), "raw_sha256": fingerprint, "raw_start": str(raw.index.min()),
        "raw_end": str(raw.index.max()), "hourly_rows": len(hourly),
        "hourly_start": str(hourly.index.min()), "hourly_end": str(hourly.index.max()),
        "empty_hours": int((hourly["SourceReadings"] == 0).sum()),
        "incomplete_hours": int((hourly["SourceReadings"] < 12).sum()),
        "missing_by_field": hourly.isna().sum().to_dict(),
        "mean_absolute_zone_discrepancy": float(discrepancy.abs().mean()),
        "mean_total_minus_zone_sum": float(discrepancy.mean()),
        "zone_discrepancy_hours": len(discrepancy),
    }
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def load_hourly(path: Path = HOURLY_PATH) -> pd.DataFrame:
    """Load the checked-in interval-end archive with explicit missing hours."""
    return normalize_hourly(pd.read_csv(path))


if __name__ == "__main__":
    print(prepare_hourly())
