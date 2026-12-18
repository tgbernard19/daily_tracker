from datetime import date, time, timedelta

import numpy as np
import pytest

from app import insights
from app.insights import MIN_PAIRS, RELATIONSHIPS
from scripts.seed_demo import make_bundle

from .conftest import entry_payload

TODAY = date(2026, 6, 30)


def _rows(n, mood=None, sleep_hours=None, start=None):
    """Entry dicts as the API layer hands them to insights.compute."""
    start = start or TODAY - timedelta(days=n - 1)
    rows = []
    for i in range(n):
        hours = 8.0 if sleep_hours is None else float(sleep_hours[i])
        rows.append(
            {
                "entry_date": start + timedelta(days=i),
                "mood_score": 5 if mood is None else int(mood[i]),
                "energy_score": 5,
                "productivity_score": 5,
                "sleep_quality": 5,
                "bed_time": time(23, 0),
                "wake_time": time(7, 0),
                "sleep_duration_hours": hours,
            }
        )
    return rows


def _rel(result, rel_id):
    return next(r for r in result["relationships"] if r["id"] == rel_id)


# ---- statistics ---------------------------------------------------------
def test_average_ranks_handles_ties():
    ranks = insights.average_ranks(np.array([10.0, 20.0, 20.0, 30.0]))
    assert ranks.tolist() == [1.0, 2.5, 2.5, 4.0]


def test_spearman_known_values():
    x = np.arange(10.0)
    assert insights.spearman(x, x**3) == pytest.approx(1.0)
    assert insights.spearman(x, -x) == pytest.approx(-1.0)
    assert insights.spearman(x, np.ones(10)) is None


def test_carry_over_shrinks_the_effective_sample():
    trending = np.arange(40.0)
    rng = np.random.default_rng(0)
    assert insights.effective_sample_size(trending, trending) < 10
    noise_x, noise_y = rng.normal(size=40), rng.normal(size=40)
    assert insights.effective_sample_size(noise_x, noise_y) > 30


def test_interval_widens_with_less_data():
    wide = insights.correlation_interval(0.4, 15, 0.95)
    narrow = insights.correlation_interval(0.4, 150, 0.95)
    assert wide[0] < narrow[0] < 0.4 < narrow[1] < wide[1]
    assert wide[0] < 0 < narrow[0]


# ---- relationships ------------------------------------------------------
def test_empty_database():
    result = insights.compute([], [], TODAY)
    assert result["n_entries"] == 0
    assert result["streak"]["current"] == 0
    assert all(r["status"] == "not_enough_data" for r in result["relationships"])


def test_nothing_is_claimed_below_the_minimum():
    n = MIN_PAIRS - 1
    perfect = np.linspace(5, 9, n)
    result = insights.compute(_rows(n, mood=np.linspace(1, 10, n), sleep_hours=perfect), [], TODAY)
    rel = _rel(result, "sleep_hours_mood")
    assert rel["status"] == "not_enough_data"
    assert rel["rho"] is None and rel["points"] == []


def test_a_constant_variable_is_not_a_finding():
    n = 30
    result = insights.compute(_rows(n, sleep_hours=np.linspace(5, 9, n)), [], TODAY)
    assert _rel(result, "sleep_hours_mood")["status"] == "not_enough_data"


def test_a_real_effect_is_found():
    rng = np.random.default_rng(1)
    n = 90
    hours = np.clip(7.3 + rng.normal(0, 1, n), 4, 10)
    mood = np.clip(np.round(5.5 + 1.5 * (hours - 7.3) + rng.normal(0, 1, n)), 1, 10)
    rel = _rel(insights.compute(_rows(n, mood=mood, sleep_hours=hours), [], TODAY), "sleep_hours_mood")
    assert rel["status"] == "consistent"
    assert rel["rho"] > 0.5 and rel["ci_low"] > 0
    assert rel["split"]["high_mean"] > rel["split"]["low_mean"]
    assert "higher mood" in rel["summary"]


def test_pure_noise_is_rarely_called_a_link():
    """Calibration: on independent, day-to-day-correlated noise, 'possible'
    should show up about 5% of the time and 'consistent' almost never."""
    rng = np.random.default_rng(2)

    def drifting(n):
        out, value = [], 0.0
        for _ in range(n):
            value = 0.6 * value + rng.normal()
            out.append(value)
        return np.array(out)

    trials, flagged, consistent = 300, 0, 0
    for _ in range(trials):
        n = 45
        hours = np.clip(7.3 + 0.8 * drifting(n), 4, 10)
        mood = np.clip(np.round(5.5 + 1.5 * drifting(n)), 1, 10)
        table = insights._day_table(_rows(n, mood=mood, sleep_hours=hours), [])
        rel = insights.analyse_relationship(RELATIONSHIPS[0], table, len(RELATIONSHIPS))
        flagged += rel["status"] in ("possible", "consistent")
        consistent += rel["status"] == "consistent"
    assert flagged / trials < 0.10
    assert consistent / trials < 0.02


def test_demo_data_recovers_its_planted_effects():
    bundle = make_bundle(days=240, end=TODAY, seed=7)
    entries = []
    for e in bundle["entries"]:
        bed, wake = time.fromisoformat(e["bed_time"]), time.fromisoformat(e["wake_time"])
        entries.append(
            {
                **e,
                "entry_date": date.fromisoformat(e["entry_date"]),
                "bed_time": bed,
                "wake_time": wake,
                "sleep_duration_hours": insights_sleep(bed, wake),
            }
        )
    meals = [
        {
            **m,
            "meal_date": date.fromisoformat(m["meal_date"]),
            "meal_time": time.fromisoformat(m["meal_time"]),
        }
        for m in bundle["meals"]
    ]
    result = insights.compute(entries, meals, TODAY)
    energy = _rel(result, "sleep_hours_energy")
    late_meal = _rel(result, "last_meal_sleep_quality")
    assert energy["status"] == "consistent" and energy["rho"] > 0
    assert late_meal["status"] == "consistent" and late_meal["rho"] < 0
    assert "lower sleep quality" in late_meal["summary"]


def insights_sleep(bed, wake):
    from app.sleep import sleep_duration_hours

    return sleep_duration_hours(bed, wake)


def test_last_meal_is_paired_with_the_following_night():
    entries = _rows(2)
    day1, day2 = entries[0]["entry_date"], entries[1]["entry_date"]
    entries[1]["bed_time"] = time(23, 30)
    meals = [
        {"meal_date": day1, "meal_time": time(12, 0), "satisfaction_score": 6},
        {"meal_date": day1, "meal_time": time(20, 30), "satisfaction_score": 8},
    ]
    table = insights._day_table(entries, meals)
    assert table[day1]["meal_satisfaction"] == 7
    assert "last_meal_prev" not in table[day1]
    assert table[day2]["last_meal_prev"] == 20.5
    assert table[day2]["meal_to_bed_gap"] == 3.0  # 20:30 to 23:30


def test_bedtime_after_midnight_counts_as_later():
    entries = _rows(2)
    entries[0]["bed_time"], entries[1]["bed_time"] = time(23, 0), time(0, 30)
    table = insights._day_table(entries, [])
    values = [table[e["entry_date"]]["bedtime"] for e in entries]
    assert values == [11.0, 12.5]


# ---- descriptive --------------------------------------------------------
def test_streaks():
    def days(*offsets):
        return {TODAY - timedelta(days=o) for o in offsets}

    assert insights.streaks(days(0, 1, 2), TODAY)["current"] == 3
    # Not logged yet today: yesterday's streak is still alive.
    s = insights.streaks(days(1, 2, 3, 10, 11, 12, 13, 14), TODAY)
    assert (s["current"], s["longest"], s["logged_today"]) == (3, 5, False)
    assert insights.streaks(days(2, 3), TODAY)["current"] == 0
    assert insights.streaks(days(0, 5, 40), TODAY)["logged_last_30"] == 2


def test_averages_windows():
    mood = [2] * 7 + [8] * 7  # previous 7 days, then the last 7
    result = insights.compute(_rows(14, mood=mood), [], TODAY)
    avg = result["averages"]["mood_score"]
    assert avg["last_7"] == {"mean": 8.0, "n": 7}
    assert avg["prev_7"] == {"mean": 2.0, "n": 7}
    assert avg["overall"] == {"mean": 5.0, "n": 14}


def test_weekday_patterns_say_when_data_is_thin():
    thin = insights.compute(_rows(14), [], TODAY)["weekday"]["mood_score"]
    assert thin["enough_data"] is False
    assert [d["n"] for d in thin["days"]] == [2] * 7
    enough = insights.compute(_rows(21), [], TODAY)["weekday"]["mood_score"]
    assert enough["enough_data"] is True
    assert [d["weekday"] for d in enough["days"]][0] == "Monday"


def test_insights_endpoint(client):
    for i in range(3):
        day = TODAY - timedelta(days=i)
        client.put(f"/api/daily-entries/{day}", json=entry_payload())
    body = client.get("/api/insights", params={"today": str(TODAY)}).json()
    assert body["n_entries"] == 3
    assert body["streak"]["current"] == 3
    assert body["averages"]["sleep_duration_hours"]["overall"]["mean"] == 8.0
    assert len(body["relationships"]) == len(RELATIONSHIPS)
