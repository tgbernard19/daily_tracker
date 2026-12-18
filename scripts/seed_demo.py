"""Make a database of invented data, to try the app before you have your own.

    python -m scripts.seed_demo                 # writes demo.db (120 days)
    DAILY_TRACKER_DB=demo.db python run.py      # open the app on it

The invented person has two real effects built in, and nothing else:
more sleep gives more energy, and a late last meal gives worse sleep.
Every other pattern the Review tab shows on this data is chance.
"""
from __future__ import annotations

import argparse
from datetime import date, time, timedelta

import numpy as np


def _clock(hours: float) -> str:
    minutes = int(round((hours % 24) * 60 / 5) * 5) % (24 * 60)
    return time(minutes // 60, minutes % 60).strftime("%H:%M")


def _score(value: float) -> int:
    return int(min(10, max(1, round(value))))


def make_bundle(days: int = 120, end: date | None = None, seed: int = 7, skip: float = 0.08) -> dict:
    """An export-format bundle of invented entries and meals ending at ``end``."""
    rng = np.random.default_rng(seed)
    end = end or date.today()
    start = end - timedelta(days=days - 1)
    entries, meals = [], []
    previous_dinner = 19.0
    mood_drift = 0.0
    for i in range(days):
        day = start + timedelta(days=i)
        weekend = day.weekday() >= 5

        # Last night's sleep, recorded on this day's entry.
        bed = 23.0 + rng.normal(0, 0.7) + (0.6 if day.weekday() in (5, 6) else 0)
        sleep_hours = float(np.clip(7.3 + rng.normal(0, 0.9) + (0.5 if weekend else 0), 4, 10.5))
        quality = 7.0 - 0.9 * (previous_dinner - 19.0) + rng.normal(0, 1.2)  # planted effect
        energy = 5.5 + 1.1 * (sleep_hours - 7.3) + rng.normal(0, 1.2)  # planted effect
        mood_drift = 0.6 * mood_drift + rng.normal(0, 1.0)
        mood = 6.3 + mood_drift
        productivity = 6.0 + rng.normal(0, 1.5) - (1.0 if weekend else 0)

        # Today's meals.
        dinner = float(np.clip(19.0 + rng.normal(0, 1.1), 17, 22.5))
        todays_meals = [
            ("breakfast", 7.8 + rng.normal(0, 0.4), "Oats and coffee"),
            ("lunch", 12.6 + rng.normal(0, 0.4), "Sandwich"),
            ("dinner", dinner, "Pasta"),
        ]
        previous_dinner = dinner

        if rng.random() < skip and i != days - 1:
            continue  # a day that was never logged
        entries.append(
            {
                "entry_date": day.isoformat(),
                "mood_score": _score(mood),
                "energy_score": _score(energy),
                "productivity_score": _score(productivity),
                "general_notes": "Invented demo data",
                "bed_time": _clock(bed),
                "wake_time": _clock(bed + sleep_hours),
                "sleep_quality": _score(quality),
            }
        )
        for meal_type, hour, description in todays_meals:
            meals.append(
                {
                    "meal_date": day.isoformat(),
                    "meal_time": _clock(hour),
                    "meal_type": meal_type,
                    "description": description,
                    "satisfaction_score": _score(6.5 + rng.normal(0, 1.5)),
                }
            )
    return {"format_version": 1, "entries": entries, "meals": meals}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--db", default="demo.db", help="database file to create (default demo.db)")
    parser.add_argument("--days", type=int, default=120)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()

    import os
    from pathlib import Path

    path = Path(args.db).resolve()
    if path.exists():
        raise SystemExit(f"{path} already exists; delete it or choose another --db")
    os.environ["DAILY_TRACKER_DB"] = str(path)

    from app import schemas
    from app.api.data import import_data
    from app.database import get_db
    from app.migrate import upgrade_database

    upgrade_database()
    db = next(get_db())
    try:
        bundle = schemas.ExportBundle(**make_bundle(args.days, seed=args.seed))
        result = import_data(bundle, "skip", db)
    finally:
        db.close()
    print(f"Wrote {path}: {result.entries_added} entries, {result.meals_added} meals")

if __name__ == "__main__":
    main()
