"""Deployment configuration for the verified live grid and SQLite storage."""
from dataclasses import dataclass
import math
import os
from pathlib import Path
from zoneinfo import ZoneInfo

from .grid_data import ROOT


@dataclass(frozen=True)
class LiveGrid:
    timezone: str
    latitude: float
    longitude: float
    provenance: str
    weather_features: bool = False

    def __post_init__(self) -> None:
        ZoneInfo(self.timezone)
        if not math.isfinite(self.latitude) or not -90 <= self.latitude <= 90:
            raise ValueError("Grid latitude must be between -90 and 90.")
        if not math.isfinite(self.longitude) or not -180 <= self.longitude <= 180:
            raise ValueError("Grid longitude must be between -180 and 180.")
        if not self.provenance.strip():
            raise ValueError("A verified grid source reference is required.")


def live_configuration() -> LiveGrid | None:
    """Require an operator-verified source reference before activating live mode."""
    source = os.getenv("SMARTGRID_VERIFIED_SOURCE", "").strip()
    if not source:
        return None
    try:
        return LiveGrid(os.environ["SMARTGRID_TIMEZONE"], float(os.environ["SMARTGRID_LATITUDE"]),
                        float(os.environ["SMARTGRID_LONGITUDE"]), source,
                        os.getenv("SMARTGRID_ENABLE_WEATHER_FEATURES", "0") == "1")
    except (KeyError, ValueError) as exc:
        raise ValueError("Live mode requires a valid timezone, latitude and longitude.") from exc


def storage_path() -> Path:
    """Resolve a configurable local or mounted SQLite database path."""
    return Path(os.getenv("SMARTGRID_DB_PATH", ROOT / "data/observed/grid_v2.sqlite3")).expanduser()


def read_only() -> bool:
    """Disable writing from a publicly shared dashboard when configured."""
    return os.getenv("SMARTGRID_READ_ONLY", "0") == "1"
