"""Dashboard storage scope, with isolated temporary SQLite files for public sessions."""
from pathlib import Path
from tempfile import TemporaryDirectory

from .grid_config import storage_mode, storage_path
from .grid_storage import GridStore


def dashboard_store(state, *, write: bool = False) -> GridStore | None:
    mode = storage_mode()
    if mode == "session":
        directory = state.get("grid_session_directory")
        if directory is None:
            if not write:
                return None
            directory = TemporaryDirectory(prefix="smartgrid-session-")
            state["grid_session_directory"] = directory
        path = Path(directory.name) / "session.sqlite3"
    else:
        path = storage_path()
    if write:
        return GridStore(path, readonly=mode == "readonly", sandbox=mode == "session")
    return GridStore(path, readonly=True) if path.is_file() else None
