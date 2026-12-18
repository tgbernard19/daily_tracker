"""Runtime configuration, read from environment variables."""
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def database_url() -> str:
    """SQLAlchemy URL of the tracker database.

    ``DAILY_TRACKER_DB`` may hold a file path or a full SQLAlchemy URL. The
    default is ``daily_tracker.db`` in the project root, wherever the app is
    started from.
    """
    raw = os.environ.get("DAILY_TRACKER_DB", "").strip()
    if not raw:
        return f"sqlite:///{PROJECT_ROOT / 'daily_tracker.db'}"
    if "://" in raw:
        return raw
    return f"sqlite:///{Path(raw).expanduser().resolve()}"
