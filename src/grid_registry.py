"""Release selection and rollback for the trusted model bundle and its interval policy."""
from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Release:
    identifier: str
    point_model: str
    intervals: str
    status: str


RELEASES = {
    "3.0": Release("3.0", "Compact hourly champion", "Historical residual bank", "Default serving release"),
    "2.0-compat": Release("2.0-compat", "Compact hourly champion", "Original fixed split conformal", "Rollback release"),
}
CHALLENGER = Release("2.1-lead-policy", "Lead-specific model selection", "Nested research calibration",
                     "Research only · prospective data unavailable")


def serving_release(name: str | None = None) -> Release:
    """Select a known immutable release. Research-only candidates cannot serve."""
    name = name or os.getenv("SMARTGRID_MODEL_RELEASE", "3.0")
    try:
        return RELEASES[name]
    except KeyError as exc:
        raise ValueError("SMARTGRID_MODEL_RELEASE must be 3.0 or 2.0-compat.") from exc
