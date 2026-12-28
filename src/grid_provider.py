"""Contract for demand reads and the operator-attested SQLite CSV provider."""
from dataclasses import dataclass
from typing import Protocol

import pandas as pd

from .grid_config import LiveGrid
from .grid_data import HOUR
from .grid_storage import GridStore


class DemandProvider(Protocol):
    """A provider must return only verified observations known at the cutoff."""

    def recent(self, grid: LiveGrid, *, as_of: pd.Timestamp) -> pd.DataFrame:
        """Read validated, source-matched hourly observations."""
        ...


@dataclass(frozen=True)
class VerifiedCsvProvider:
    """Read the configured grid's operator-attested imports from SQLite."""

    store: GridStore

    def recent(self, grid: LiveGrid, *, as_of: pd.Timestamp) -> pd.DataFrame:
        return self.store.actuals(source=grid.provenance, since=as_of - 57 * 24 * HOUR, as_of=as_of)
