import pytest
from fastapi.testclient import TestClient

from app import database


@pytest.fixture()
def db_path(tmp_path, monkeypatch):
    """Point the app at a fresh database file for one test."""
    path = tmp_path / "test.db"
    monkeypatch.setenv("DAILY_TRACKER_DB", str(path))
    database.reset_engine()
    yield path
    database.reset_engine()


@pytest.fixture()
def client(db_path):
    from app.main import app

    with TestClient(app) as test_client:  # runs the startup migration
        yield test_client


def entry_payload(**overrides) -> dict:
    payload = {
        "mood_score": 7,
        "energy_score": 6,
        "productivity_score": 8,
        "mood_elaboration": "Pretty good",
        "general_notes": None,
        "bed_time": "23:00",
        "wake_time": "07:00",
        "sleep_quality": 7,
    }
    payload.update(overrides)
    return payload
