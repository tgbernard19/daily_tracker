"""Daily entries: one per calendar day, addressed by date."""
import json
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db

router = APIRouter()

ENTRY_FIELDS = tuple(schemas.EntryIn.model_fields)


def now() -> datetime:
    return datetime.now().replace(microsecond=0)


def check_not_future(day: date) -> None:
    # One day of slack so a client in a timezone ahead of the server still works.
    if day > date.today() + timedelta(days=1):
        raise HTTPException(422, "That date is in the future")


def get_entry(db: Session, day: date) -> models.DailyEntry | None:
    return db.scalar(select(models.DailyEntry).where(models.DailyEntry.entry_date == day))


def snapshot(entry: models.DailyEntry) -> dict:
    data = schemas.EntryIn.model_validate(entry, from_attributes=True).model_dump(mode="json")
    data["updated_at"] = entry.updated_at.isoformat()
    return data


def save_entry(db: Session, day: date, payload: schemas.EntryIn) -> tuple[models.DailyEntry, str]:
    """Create or update the entry for ``day``. Returns (entry, "created"|"updated"|"unchanged").

    Does not commit. An update stores the previous values as a revision first.
    """
    values = payload.model_dump()
    entry = get_entry(db, day)
    stamp = now()
    if entry is None:
        entry = models.DailyEntry(entry_date=day, created_at=stamp, updated_at=stamp, **values)
        db.add(entry)
        return entry, "created"
    if all(getattr(entry, k) == v for k, v in values.items()):
        return entry, "unchanged"
    db.add(
        models.EntryRevision(
            entry_date=day, action="update", replaced_at=stamp, snapshot=json.dumps(snapshot(entry))
        )
    )
    for key, value in values.items():
        setattr(entry, key, value)
    entry.updated_at = stamp
    return entry, "updated"


@router.get("", response_model=list[schemas.EntryOut])
def list_entries(
    start: date | None = None, end: date | None = None, db: Session = Depends(get_db)
):
    """All entries, oldest first, optionally limited to ``start``..``end`` inclusive."""
    query = select(models.DailyEntry).order_by(models.DailyEntry.entry_date)
    if start:
        query = query.where(models.DailyEntry.entry_date >= start)
    if end:
        query = query.where(models.DailyEntry.entry_date <= end)
    return db.scalars(query).all()


@router.get("/{entry_date}", response_model=schemas.EntryOut)
def read_entry(entry_date: date, db: Session = Depends(get_db)):
    entry = get_entry(db, entry_date)
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No entry for this date")
    return entry


@router.put("/{entry_date}", response_model=schemas.EntryOut)
def upsert_entry(
    entry_date: date,
    payload: schemas.EntryIn,
    response: Response,
    db: Session = Depends(get_db),
):
    """Save the entry for a date: 201 if it is new, 200 if it replaced one."""
    check_not_future(entry_date)
    entry, outcome = save_entry(db, entry_date, payload)
    db.commit()
    db.refresh(entry)
    if outcome == "created":
        response.status_code = status.HTTP_201_CREATED
    return entry


@router.delete("/{entry_date}", status_code=status.HTTP_204_NO_CONTENT)
def delete_entry(entry_date: date, db: Session = Depends(get_db)):
    """Delete an entry. Its last values stay in the history, so it can be restored."""
    entry = get_entry(db, entry_date)
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No entry for this date")
    db.add(
        models.EntryRevision(
            entry_date=entry_date,
            action="delete",
            replaced_at=now(),
            snapshot=json.dumps(snapshot(entry)),
        )
    )
    db.delete(entry)
    db.commit()


@router.get("/{entry_date}/history", response_model=list[schemas.RevisionOut])
def entry_history(entry_date: date, db: Session = Depends(get_db)):
    """Earlier versions of this date's entry, newest first."""
    rows = db.scalars(
        select(models.EntryRevision)
        .where(models.EntryRevision.entry_date == entry_date)
        .order_by(models.EntryRevision.id.desc())
    ).all()
    return [
        schemas.RevisionOut(
            id=r.id,
            entry_date=r.entry_date,
            action=r.action,
            replaced_at=r.replaced_at,
            snapshot=json.loads(r.snapshot),
        )
        for r in rows
    ]
