from datetime import date, timedelta

from .conftest import entry_payload

BASE = "/api/daily-entries"


def test_health(client):
    assert client.get("/health").json() == {"status": "healthy"}


def test_create_then_read(client):
    r = client.put(f"{BASE}/2026-03-10", json=entry_payload())
    assert r.status_code == 201
    body = r.json()
    assert body["entry_date"] == "2026-03-10"
    assert body["bed_time"] == "23:00:00"
    assert body["sleep_duration_hours"] == 8.0

    r = client.get(f"{BASE}/2026-03-10")
    assert r.status_code == 200
    assert r.json()["mood_score"] == 7


def test_one_entry_per_day_and_edit_history(client):
    client.put(f"{BASE}/2026-03-10", json=entry_payload(mood_score=4))
    r = client.put(f"{BASE}/2026-03-10", json=entry_payload(mood_score=9))
    assert r.status_code == 200  # replaced, not duplicated
    assert r.json()["mood_score"] == 9
    assert len(client.get(BASE).json()) == 1

    history = client.get(f"{BASE}/2026-03-10/history").json()
    assert len(history) == 1
    assert history[0]["action"] == "update"
    assert history[0]["snapshot"]["mood_score"] == 4


def test_saving_identical_values_adds_no_history(client):
    client.put(f"{BASE}/2026-03-10", json=entry_payload())
    client.put(f"{BASE}/2026-03-10", json=entry_payload())
    assert client.get(f"{BASE}/2026-03-10/history").json() == []


def test_delete_keeps_a_recoverable_snapshot(client):
    client.put(f"{BASE}/2026-03-10", json=entry_payload(general_notes="keep me"))
    assert client.delete(f"{BASE}/2026-03-10").status_code == 204
    assert client.get(f"{BASE}/2026-03-10").status_code == 404
    assert client.delete(f"{BASE}/2026-03-10").status_code == 404

    history = client.get(f"{BASE}/2026-03-10/history").json()
    assert history[0]["action"] == "delete"
    assert history[0]["snapshot"]["general_notes"] == "keep me"


def test_missing_entry_is_404(client):
    assert client.get(f"{BASE}/2026-03-10").status_code == 404


def test_list_is_ordered_and_filterable(client):
    for day in ("2026-03-12", "2026-03-10", "2026-03-11"):
        client.put(f"{BASE}/{day}", json=entry_payload())
    assert [e["entry_date"] for e in client.get(BASE).json()] == [
        "2026-03-10",
        "2026-03-11",
        "2026-03-12",
    ]
    r = client.get(BASE, params={"start": "2026-03-11", "end": "2026-03-11"})
    assert [e["entry_date"] for e in r.json()] == ["2026-03-11"]


def test_sleep_across_midnight_and_after_midnight(client):
    r = client.put(f"{BASE}/2026-03-10", json=entry_payload(bed_time="22:30", wake_time="06:15"))
    assert r.json()["sleep_duration_hours"] == 7.75
    r = client.put(f"{BASE}/2026-03-11", json=entry_payload(bed_time="01:00", wake_time="07:00"))
    assert r.json()["sleep_duration_hours"] == 6.0


def test_sleep_is_optional_but_must_be_complete(client):
    r = client.put(
        f"{BASE}/2026-03-10",
        json=entry_payload(bed_time=None, wake_time=None, sleep_quality=None),
    )
    assert r.status_code == 201
    assert r.json()["sleep_duration_hours"] is None

    r = client.put(f"{BASE}/2026-03-11", json=entry_payload(wake_time=None))
    assert r.status_code == 422


def test_implausible_sleep_is_rejected(client):
    # Swapped times would mean a 16+ hour night.
    r = client.put(f"{BASE}/2026-03-10", json=entry_payload(bed_time="07:00", wake_time="03:00"))
    assert r.status_code == 422
    r = client.put(f"{BASE}/2026-03-10", json=entry_payload(bed_time="07:00", wake_time="07:00"))
    assert r.status_code == 422


def test_scores_must_be_1_to_10(client):
    for bad in (0, 11):
        r = client.put(f"{BASE}/2026-03-10", json=entry_payload(mood_score=bad))
        assert r.status_code == 422
    r = client.put(f"{BASE}/2026-03-10", json=entry_payload(sleep_quality=11))
    assert r.status_code == 422


def test_future_dates_are_rejected(client):
    future = date.today() + timedelta(days=5)
    assert client.put(f"{BASE}/{future}", json=entry_payload()).status_code == 422


def test_blank_notes_are_stored_as_null(client):
    r = client.put(f"{BASE}/2026-03-10", json=entry_payload(mood_elaboration="   "))
    assert r.json()["mood_elaboration"] is None
