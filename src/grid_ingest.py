"""Validate browser-uploaded demand CSVs before admission or source attestation."""
from io import BytesIO, StringIO
import csv

import pandas as pd

from .grid_data import TARGETS, TIME

MAX_CSV_BYTES = 5_000_000
MAX_ROWS = 10_000


def parse_demand_csv(payload: bytes) -> pd.DataFrame:
    """Accept UTF-8 comma-separated data with an unambiguous four-series header."""
    if not payload or len(payload) > MAX_CSV_BYTES:
        raise ValueError("Upload a non-empty CSV up to 5 MB.")
    if bytes([0]) in payload:
        raise ValueError("Upload text CSV data without binary content.")
    try:
        text = payload.decode("utf-8-sig")
        reader = csv.reader(StringIO(text, newline=""), strict=True)
        header = next(reader, [])
        required = {TIME, *TARGETS}
        if len(header) != len(set(header)) or not required.issubset(header):
            raise ValueError("CSV headers must include Datetime, all three zones, and Power demand without duplicates.")
        if set(header) - required - {"source", "recorded_at"}:
            raise ValueError("CSV has unexpected columns. Use the observation template.")
        for count, row in enumerate(reader, start=1):
            if count > MAX_ROWS or len(row) != len(header):
                raise ValueError("CSV must have up to 10,000 rows with the same number of fields as the header.")
    except (UnicodeError, csv.Error) as exc:
        raise ValueError("The file is not a valid UTF-8 CSV.") from exc
    # An exported provenance column is informational. Only the server-side
    # provider configuration and explicit operator attestation admit it as verified.
    return pd.read_csv(BytesIO(payload), usecols=[TIME, *TARGETS], nrows=MAX_ROWS)
