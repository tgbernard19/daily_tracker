"""Database tables.

One ``DailyEntry`` per calendar day. The sleep fields describe the night that
*ended* on the morning of ``entry_date``: bedtime may fall on the previous
calendar day, so only clock times are stored and the duration is derived.
Meals hang off a date rather than an entry, so a meal can be logged before the
day's entry exists.
"""
from datetime import date, datetime, time

from sqlalchemy import CheckConstraint, Date, DateTime, Integer, String, Text, Time
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .sleep import sleep_duration_hours

MEAL_TYPES = ("breakfast", "lunch", "dinner", "snack")


def _score_check(col: str, nullable: bool = False) -> CheckConstraint:
    rule = f"{col} BETWEEN 1 AND 10"
    if nullable:
        rule = f"{col} IS NULL OR ({rule})"
    return CheckConstraint(rule, name=f"ck_{col}_range")


class DailyEntry(Base):
    __tablename__ = "daily_entries"
    __table_args__ = (
        _score_check("mood_score"),
        _score_check("energy_score"),
        _score_check("productivity_score"),
        _score_check("sleep_quality", nullable=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry_date: Mapped[date] = mapped_column(Date, unique=True, nullable=False)

    mood_score: Mapped[int] = mapped_column(Integer, nullable=False)
    energy_score: Mapped[int] = mapped_column(Integer, nullable=False)
    productivity_score: Mapped[int] = mapped_column(Integer, nullable=False)

    mood_elaboration: Mapped[str | None] = mapped_column(Text)
    energy_elaboration: Mapped[str | None] = mapped_column(Text)
    productivity_elaboration: Mapped[str | None] = mapped_column(Text)
    general_notes: Mapped[str | None] = mapped_column(Text)

    bed_time: Mapped[time | None] = mapped_column(Time)
    wake_time: Mapped[time | None] = mapped_column(Time)
    sleep_quality: Mapped[int | None] = mapped_column(Integer)
    sleep_notes: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    @property
    def sleep_duration_hours(self) -> float | None:
        return sleep_duration_hours(self.bed_time, self.wake_time)


class EntryRevision(Base):
    """A snapshot of an entry as it was before an update or a delete."""

    __tablename__ = "entry_revisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)  # "update" | "delete"
    replaced_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    snapshot: Mapped[str] = mapped_column(Text, nullable=False)  # JSON of the old values


class MealEntry(Base):
    __tablename__ = "meal_entries"
    __table_args__ = (_score_check("satisfaction_score", nullable=True),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meal_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    meal_time: Mapped[time] = mapped_column(Time, nullable=False)
    meal_type: Mapped[str] = mapped_column(String(16), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    satisfaction_score: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
