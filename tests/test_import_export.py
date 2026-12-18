from .conftest import entry_payload
from .test_meals import meal


def _seed(client):
    client.put("/api/daily-entries/2026-03-10", json=entry_payload(mood_score=3))
    client.put("/api/daily-entries/2026-03-11", json=entry_payload(mood_score=8))
    client.post("/api/meals", json=meal())


def test_export_round_trips_into_an_empty_database(client, tmp_path, monkeypatch):
    _seed(client)
    bundle = client.get("/api/export").json()
    assert bundle["format_version"] == 1
    assert len(bundle["entries"]) == 2 and len(bundle["meals"]) == 1

    for day in ("2026-03-10", "2026-03-11"):
        client.delete(f"/api/daily-entries/{day}")
    for m in client.get("/api/meals").json():
        client.delete(f"/api/meals/{m['id']}")

    result = client.post("/api/import", json=bundle).json()
    assert result == {
        "entries_added": 2,
        "entries_updated": 0,
        "entries_skipped": 0,
        "meals_added": 1,
        "meals_skipped": 0,
    }
    again = client.get("/api/export").json()
    assert again["entries"] == bundle["entries"]
    assert again["meals"] == bundle["meals"]


def test_import_skips_existing_by_default(client):
    _seed(client)
    bundle = client.get("/api/export").json()
    bundle["entries"][0]["mood_score"] = 10
    result = client.post("/api/import", json=bundle).json()
    assert result["entries_skipped"] == 2 and result["meals_skipped"] == 1
    assert client.get("/api/daily-entries/2026-03-10").json()["mood_score"] == 3


def test_import_overwrite_replaces_and_keeps_history(client):
    _seed(client)
    bundle = client.get("/api/export").json()
    bundle["entries"][0]["mood_score"] = 10
    result = client.post("/api/import", params={"on_conflict": "overwrite"}, json=bundle).json()
    assert result["entries_updated"] == 1
    assert result["entries_skipped"] == 1  # the identical one
    assert client.get("/api/daily-entries/2026-03-10").json()["mood_score"] == 10
    history = client.get("/api/daily-entries/2026-03-10/history").json()
    assert history[0]["snapshot"]["mood_score"] == 3


def test_invalid_import_changes_nothing(client):
    bundle = {
        "entries": [
            {"entry_date": "2026-03-10", **entry_payload()},
            {"entry_date": "2026-03-11", **entry_payload(mood_score=99)},
        ]
    }
    assert client.post("/api/import", json=bundle).status_code == 422
    assert client.get("/api/daily-entries").json() == []
