"""Sleep arithmetic on clock times.

Bedtime and wake time are stored as clock times. Bedtime usually falls on the
evening before the entry's date and wake time on the morning of it, so the
duration is the forward distance from bedtime to wake time around the clock.
"""
from datetime import time

MAX_SLEEP_HOURS = 18.0


def _hours(t: time) -> float:
    return t.hour + t.minute / 60 + t.second / 3600


def sleep_duration_hours(bed: time | None, wake: time | None) -> float | None:
    """Hours from bedtime forward to wake time, or None if either is missing."""
    if bed is None or wake is None:
        return None
    return round((_hours(wake) - _hours(bed)) % 24, 4)


def hours_after_noon(t: time | None) -> float | None:
    """Clock time as hours since noon (23:00 -> 11.0, 01:30 -> 13.5).

    Bedtimes straddle midnight; counting from noon keeps them on one
    continuous scale where a bigger number always means "later".
    """
    if t is None:
        return None
    return round((_hours(t) - 12) % 24, 4)


def clock_hours(t: time | None) -> float | None:
    return None if t is None else round(_hours(t), 4)
