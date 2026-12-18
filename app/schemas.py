"""Request and response shapes."""
from datetime import date, datetime, time
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .sleep import MAX_SLEEP_HOURS, sleep_duration_hours

Score = Field(..., ge=1, le=10)
OptionalScore = Field(None, ge=1, le=10)
MealType = Literal["breakfast", "lunch", "dinner", "snack"]


def _blank_to_none(value):
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


class EntryIn(BaseModel):
    """Everything about one day. The date itself comes from the URL."""

    mood_score: int = Score
    energy_score: int = Score
    productivity_score: int = Score

    mood_elaboration: Optional[str] = None
    energy_elaboration: Optional[str] = None
    productivity_elaboration: Optional[str] = None
    general_notes: Optional[str] = None

    bed_time: Optional[time] = Field(None, description="When you went to bed last night")
    wake_time: Optional[time] = Field(None, description="When you woke up this morning")
    sleep_quality: Optional[int] = OptionalScore
    sleep_notes: Optional[str] = None

    _strip = field_validator(
        "mood_elaboration",
        "energy_elaboration",
        "productivity_elaboration",
        "general_notes",
        "sleep_notes",
        mode="before",
    )(_blank_to_none)

    @field_validator("bed_time", "wake_time")
    @classmethod
    def _naive_minutes(cls, v: time | None) -> time | None:
        return None if v is None else v.replace(second=0, microsecond=0, tzinfo=None)

    @model_validator(mode="after")
    def _sleep_is_consistent(self):
        if (self.bed_time is None) != (self.wake_time is None):
            raise ValueError("give both bed_time and wake_time, or neither")
        hours = sleep_duration_hours(self.bed_time, self.wake_time)
        if hours is not None:
            if hours == 0:
                raise ValueError("bed_time and wake_time are the same")
            if hours > MAX_SLEEP_HOURS:
                raise ValueError(
                    f"bed_time to wake_time is {hours:.1f} hours; "
                    "check that the two are not swapped"
                )
        return self


class EntryOut(EntryIn):
    model_config = ConfigDict(from_attributes=True)

    id: int
    entry_date: date
    sleep_duration_hours: Optional[float] = None
    created_at: datetime
    updated_at: datetime


class RevisionOut(BaseModel):
    id: int
    entry_date: date
    action: str
    replaced_at: datetime
    snapshot: dict


class MealIn(BaseModel):
    meal_date: date
    meal_time: time
    meal_type: MealType
    description: str = Field(..., min_length=1)
    satisfaction_score: Optional[int] = OptionalScore

    @field_validator("meal_type", mode="before")
    @classmethod
    def _lower(cls, v):
        return v.strip().lower() if isinstance(v, str) else v

    @field_validator("description", mode="before")
    @classmethod
    def _strip_description(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("meal_time")
    @classmethod
    def _naive_minutes(cls, v: time) -> time:
        return v.replace(second=0, microsecond=0, tzinfo=None)


class MealOut(MealIn):
    model_config = ConfigDict(from_attributes=True)

    id: int


class ExportedEntry(EntryIn):
    entry_date: date


class ExportBundle(BaseModel):
    """The portable form of all data: what export writes and import reads."""

    format_version: int = 1
    exported_at: Optional[datetime] = None
    entries: list[ExportedEntry] = []
    meals: list[MealIn] = []


class ImportResult(BaseModel):
    entries_added: int
    entries_updated: int
    entries_skipped: int
    meals_added: int
    meals_skipped: int
