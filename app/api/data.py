"""Export, import and the computed insights."""
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import insights, models, schemas
from ..database import get_db
from .entries import now, save_entry

router = APIRouter()


def _all_entries(db: Session) -> list[models.DailyEntry]:
    return list(db.scalars(select(models.DailyEntry).order_by(models.DailyEntry.entry_date)))


def _all_meals(db: Session) -> list[models.MealEntry]:
    return list(
        db.scalars(
            select(models.MealEntry).order_by(
                models.MealEntry.meal_date, models.MealEntry.meal_time, models.MealEntry.id
            )
        )
    )


@router.get("/export", response_model=schemas.ExportBundle)
def export_data(db: Session = Depends(get_db)):
    """Everything you have logged, as one JSON document that ``/import`` accepts."""
    return schemas.ExportBundle(
        exported_at=now(),
        entries=[
            schemas.ExportedEntry.model_validate(e, from_attributes=True) for e in _all_entries(db)
        ],
        meals=[schemas.MealIn.model_validate(m, from_attributes=True) for m in _all_meals(db)],
    )


@router.post("/import", response_model=schemas.ImportResult)
def import_data(
    bundle: schemas.ExportBundle,
    on_conflict: Literal["skip", "overwrite"] = "skip",
    db: Session = Depends(get_db),
):
    """Merge an export into the database.

    A date that already has an entry is left alone (``skip``, the default) or
    replaced (``overwrite``, which keeps the old values in the entry's history).
    Meals identical to one already stored are skipped. Nothing is ever deleted.
    The whole import is one transaction.
    """
    counts = dict(
        entries_added=0, entries_updated=0, entries_skipped=0, meals_added=0, meals_skipped=0
    )
    existing_dates = {e.entry_date for e in _all_entries(db)}
    for item in bundle.entries:
        day = item.entry_date
        if day in existing_dates and on_conflict == "skip":
            counts["entries_skipped"] += 1
            continue
        payload = schemas.EntryIn(**item.model_dump(exclude={"entry_date"}))
        _, outcome = save_entry(db, day, payload)
        db.flush()
        existing_dates.add(day)
        key = {"created": "entries_added", "updated": "entries_updated"}.get(
            outcome, "entries_skipped"
        )
        counts[key] += 1

    def meal_key(m) -> tuple:
        return (m.meal_date, m.meal_time, m.meal_type, m.description, m.satisfaction_score)

    seen = {meal_key(m) for m in _all_meals(db)}
    for item in bundle.meals:
        if meal_key(item) in seen:
            counts["meals_skipped"] += 1
            continue
        db.add(models.MealEntry(created_at=now(), **item.model_dump()))
        seen.add(meal_key(item))
        counts["meals_added"] += 1
    db.commit()
    return schemas.ImportResult(**counts)


@router.get("/insights")
def read_insights(today: date | None = None, db: Session = Depends(get_db)):
    """Streaks, averages, weekday patterns and tested relationships.

    ``today`` is the client's local date (defaults to the server's) and only
    affects the streak and the "last 7 days" windows.
    """
    entries = [
        schemas.EntryOut.model_validate(e, from_attributes=True).model_dump()
        for e in _all_entries(db)
    ]
    meals = [schemas.MealOut.model_validate(m, from_attributes=True).model_dump() for m in _all_meals(db)]
    return insights.compute(entries, meals, today or date.today())
