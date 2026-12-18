"""Meals: any number per day, attached to a date."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from .entries import check_not_future, now

router = APIRouter()


def _get(db: Session, meal_id: int) -> models.MealEntry:
    meal = db.get(models.MealEntry, meal_id)
    if meal is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Meal not found")
    return meal


@router.get("", response_model=list[schemas.MealOut])
def list_meals(
    day: date | None = None,
    start: date | None = None,
    end: date | None = None,
    db: Session = Depends(get_db),
):
    """Meals in date and time order. ``day`` selects one date; ``start``/``end`` a range."""
    query = select(models.MealEntry).order_by(
        models.MealEntry.meal_date, models.MealEntry.meal_time, models.MealEntry.id
    )
    if day:
        query = query.where(models.MealEntry.meal_date == day)
    if start:
        query = query.where(models.MealEntry.meal_date >= start)
    if end:
        query = query.where(models.MealEntry.meal_date <= end)
    return db.scalars(query).all()


@router.post("", response_model=schemas.MealOut, status_code=status.HTTP_201_CREATED)
def create_meal(payload: schemas.MealIn, db: Session = Depends(get_db)):
    check_not_future(payload.meal_date)
    meal = models.MealEntry(created_at=now(), **payload.model_dump())
    db.add(meal)
    db.commit()
    db.refresh(meal)
    return meal


@router.get("/{meal_id}", response_model=schemas.MealOut)
def read_meal(meal_id: int, db: Session = Depends(get_db)):
    return _get(db, meal_id)


@router.put("/{meal_id}", response_model=schemas.MealOut)
def update_meal(meal_id: int, payload: schemas.MealIn, db: Session = Depends(get_db)):
    check_not_future(payload.meal_date)
    meal = _get(db, meal_id)
    for key, value in payload.model_dump().items():
        setattr(meal, key, value)
    db.commit()
    db.refresh(meal)
    return meal


@router.delete("/{meal_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_meal(meal_id: int, db: Session = Depends(get_db)):
    db.delete(_get(db, meal_id))
    db.commit()
