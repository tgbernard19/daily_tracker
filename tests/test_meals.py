from datetime import date, timedelta

BASE = "/api/meals"


def meal(**overrides) -> dict:
    payload = {
        "meal_date": "2026-03-10",
        "meal_time": "12:30",
        "meal_type": "lunch",
        "description": "Soup and bread",
        "satisfaction_score": 8,
    }
    payload.update(overrides)
    return payload


def test_meal_needs_no_daily_entry(client):
    r = client.post(BASE, json=meal())
    assert r.status_code == 201
    assert r.json()["meal_time"] == "12:30:00"


def test_list_by_day_in_time_order(client):
    client.post(BASE, json=meal(meal_time="19:00", meal_type="dinner"))
    client.post(BASE, json=meal(meal_time="08:00", meal_type="breakfast"))
    client.post(BASE, json=meal(meal_date="2026-03-11"))
    day = client.get(BASE, params={"day": "2026-03-10"}).json()
    assert [m["meal_type"] for m in day] == ["breakfast", "dinner"]
    assert len(client.get(BASE).json()) == 3
    assert len(client.get(BASE, params={"start": "2026-03-11"}).json()) == 1


def test_update_and_delete(client):
    meal_id = client.post(BASE, json=meal()).json()["id"]
    r = client.put(f"{BASE}/{meal_id}", json=meal(description="Salad", satisfaction_score=5))
    assert r.json()["description"] == "Salad"
    assert client.delete(f"{BASE}/{meal_id}").status_code == 204
    assert client.get(f"{BASE}/{meal_id}").status_code == 404
    assert client.put(f"{BASE}/{meal_id}", json=meal()).status_code == 404


def test_validation(client):
    assert client.post(BASE, json=meal(meal_type="brunch")).status_code == 422
    assert client.post(BASE, json=meal(description="  ")).status_code == 422
    assert client.post(BASE, json=meal(satisfaction_score=0)).status_code == 422
    future = str(date.today() + timedelta(days=5))
    assert client.post(BASE, json=meal(meal_date=future)).status_code == 422


def test_meal_type_is_case_insensitive_and_score_optional(client):
    r = client.post(BASE, json=meal(meal_type="Dinner", satisfaction_score=None))
    assert r.status_code == 201
    assert r.json()["meal_type"] == "dinner"
