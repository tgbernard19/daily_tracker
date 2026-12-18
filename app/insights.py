"""What the logged data can, and cannot yet, say.

One person's daily log is a small, noisy, autocorrelated sample, and looking
at many pairs of variables at once makes chance patterns look real. So this
module is deliberately conservative:

* It tests a short, fixed list of relationships, not every possible pair.
* It reports nothing about a pair until there are ``MIN_PAIRS`` days with
  both values.
* Each estimate is a Spearman rank correlation (robust to outliers and to the
  1-10 scales being ordinal) with a 95% confidence interval. The interval is
  widened for day-to-day carry-over: good days cluster, which makes N days
  worth fewer than N independent observations (Bartlett's effective sample
  size).
* "Possible link" needs the 95% interval to exclude zero. "Consistent link"
  needs the interval to still exclude zero after a Bonferroni correction for
  the number of relationships tested, and at least ``EARLY_PAIRS`` days.

Even a consistent link is a correlation in observational data. It can come
from a third factor (a stressful week hurts both sleep and mood) or run in
the other direction.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import NormalDist
from typing import Callable

import numpy as np

from .sleep import clock_hours, hours_after_noon

MIN_PAIRS = 14
EARLY_PAIRS = 30
MIN_PER_WEEKDAY = 3
CONFIDENCE = 0.95

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

METRICS = {
    "mood_score": "Mood",
    "energy_score": "Energy",
    "productivity_score": "Productivity",
    "sleep_duration_hours": "Sleep (hours)",
    "sleep_quality": "Sleep quality",
}


# --------------------------------------------------------------------------
# Statistics
# --------------------------------------------------------------------------
def average_ranks(values: np.ndarray) -> np.ndarray:
    """Ranks starting at 1, with ties sharing their average rank."""
    _, inverse, counts = np.unique(values, return_inverse=True, return_counts=True)
    ends = np.cumsum(counts)
    return (ends - (counts - 1) / 2.0)[inverse]


def spearman(x: np.ndarray, y: np.ndarray) -> float | None:
    """Spearman rank correlation, or None if either variable never varies."""
    rx, ry = average_ranks(x), average_ranks(y)
    if rx.std() == 0 or ry.std() == 0:
        return None
    return float(np.corrcoef(rx, ry)[0, 1])


def _lag1_autocorrelation(ranks: np.ndarray) -> float:
    centred = ranks - ranks.mean()
    denom = float((centred**2).sum())
    return 0.0 if denom == 0 else float((centred[1:] * centred[:-1]).sum() / denom)


def effective_sample_size(x: np.ndarray, y: np.ndarray) -> float:
    """How many independent days the n paired days are worth.

    Bartlett's approximation for two autocorrelated series: positive
    carry-over in both shrinks n. It is never allowed to exceed n.
    """
    n = len(x)
    carry = _lag1_autocorrelation(average_ranks(x)) * _lag1_autocorrelation(average_ranks(y))
    carry = min(max(carry, 0.0), 0.9)
    return min(float(n), n * (1 - carry) / (1 + carry))


def correlation_interval(rho: float, n_eff: float, confidence: float) -> tuple[float, float]:
    """Fisher-z confidence interval for a Spearman correlation."""
    if n_eff <= 4:
        return (-1.0, 1.0)
    z = math.atanh(min(max(rho, -0.999), 0.999))
    se = 1.03 / math.sqrt(n_eff - 3)  # 1.03: Spearman's slight inefficiency vs Pearson
    q = NormalDist().inv_cdf(1 - (1 - confidence) / 2)
    return (math.tanh(z - q * se), math.tanh(z + q * se))


# --------------------------------------------------------------------------
# Relationships to test
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Relationship:
    id: str
    x: str
    y: str
    x_label: str
    y_label: str
    x_unit: str = ""
    timing: str = "same day"


def _fmt_clock(hours: float) -> str:
    hours = hours % 24
    h, m = int(hours), int(round((hours - int(hours)) * 60))
    if m == 60:
        h, m = (h + 1) % 24, 0
    return f"{h:02d}:{m:02d}"


def _fmt_value(rel_x: str, value: float) -> str:
    if rel_x == "bedtime":
        return _fmt_clock(value + 12)
    if rel_x == "last_meal_prev":
        return _fmt_clock(value)
    if rel_x in ("sleep_duration_hours", "meal_to_bed_gap"):
        return f"{value:.1f} h"
    return f"{value:g}"


RELATIONSHIPS: list[Relationship] = [
    Relationship("sleep_hours_mood", "sleep_duration_hours", "mood_score", "sleep duration", "mood", timing="last night's sleep, today's score"),
    Relationship("sleep_hours_energy", "sleep_duration_hours", "energy_score", "sleep duration", "energy", timing="last night's sleep, today's score"),
    Relationship("sleep_hours_productivity", "sleep_duration_hours", "productivity_score", "sleep duration", "productivity", timing="last night's sleep, today's score"),
    Relationship("sleep_quality_mood", "sleep_quality", "mood_score", "sleep quality", "mood", timing="last night's sleep, today's score"),
    Relationship("sleep_quality_energy", "sleep_quality", "energy_score", "sleep quality", "energy", timing="last night's sleep, today's score"),
    Relationship("sleep_quality_productivity", "sleep_quality", "productivity_score", "sleep quality", "productivity", timing="last night's sleep, today's score"),
    Relationship("bedtime_sleep_quality", "bedtime", "sleep_quality", "a later bedtime", "sleep quality", timing="same night"),
    Relationship("bedtime_energy", "bedtime", "energy_score", "a later bedtime", "energy", timing="last night's bedtime, today's score"),
    Relationship("last_meal_sleep_quality", "last_meal_prev", "sleep_quality", "a later last meal", "sleep quality", timing="yesterday's last meal, the night that followed"),
    Relationship("last_meal_sleep_hours", "last_meal_prev", "sleep_duration_hours", "a later last meal", "sleep duration", timing="yesterday's last meal, the night that followed"),
    Relationship("meal_gap_sleep_quality", "meal_to_bed_gap", "sleep_quality", "a longer gap between last meal and bed", "sleep quality", timing="yesterday's last meal, the night that followed"),
    Relationship("meal_satisfaction_mood", "meal_satisfaction", "mood_score", "meal satisfaction", "mood"),
]


def _day_table(entries: list[dict], meals: list[dict]) -> dict[date, dict[str, float]]:
    """One row of numeric variables per logged day."""
    meals_by_day: dict[date, list[dict]] = {}
    for meal in meals:
        meals_by_day.setdefault(meal["meal_date"], []).append(meal)

    table: dict[date, dict[str, float]] = {}
    for e in entries:
        day = e["entry_date"]
        row: dict[str, float] = {}
        for key in ("mood_score", "energy_score", "productivity_score", "sleep_quality"):
            if e.get(key) is not None:
                row[key] = float(e[key])
        if e.get("sleep_duration_hours") is not None:
            row["sleep_duration_hours"] = float(e["sleep_duration_hours"])
        bedtime = hours_after_noon(e.get("bed_time"))
        if bedtime is not None:
            row["bedtime"] = bedtime

        todays = meals_by_day.get(day, [])
        scores = [m["satisfaction_score"] for m in todays if m.get("satisfaction_score") is not None]
        if scores:
            row["meal_satisfaction"] = float(np.mean(scores))

        # Yesterday's last meal belongs with the night recorded on today's entry.
        yesterdays = meals_by_day.get(day - timedelta(days=1), [])
        if yesterdays:
            last_meal = max(clock_hours(m["meal_time"]) for m in yesterdays)
            row["last_meal_prev"] = last_meal
            if bedtime is not None:
                gap = (bedtime + 12) - last_meal  # both on yesterday's 0-36 h axis
                if 0 <= gap <= 16:
                    row["meal_to_bed_gap"] = round(gap, 4)
        table[day] = row
    return table


def _strength(rho: float) -> str:
    size = abs(rho)
    if size < 0.2:
        return "weak"
    if size < 0.4:
        return "modest"
    if size < 0.6:
        return "moderate"
    return "strong"


def _median_split(rel: Relationship, x: np.ndarray, y: np.ndarray) -> dict | None:
    """Average outcome on days below versus above the typical x value."""
    median = float(np.median(x))
    is_clock = rel.x in ("bedtime", "last_meal_prev")
    wordings = (
        (x <= median, "at or before" if is_clock else "at or below", "after" if is_clock else "above"),
        (x < median, "before" if is_clock else "below", "at or after" if is_clock else "at or above"),
    )
    for low_mask, low_word, high_word in wordings:
        high_mask = ~low_mask
        if low_mask.sum() >= 3 and high_mask.sum() >= 3:
            return {
                "threshold": round(median, 2),
                "threshold_label": _fmt_value(rel.x, median),
                "low_label": f"{low_word} {_fmt_value(rel.x, median)}",
                "high_label": f"{high_word} {_fmt_value(rel.x, median)}",
                "low_mean": round(float(y[low_mask].mean()), 2),
                "low_n": int(low_mask.sum()),
                "high_mean": round(float(y[high_mask].mean()), 2),
                "high_n": int(high_mask.sum()),
            }
    return None


def analyse_relationship(rel: Relationship, table: dict[date, dict[str, float]], n_tests: int) -> dict:
    days = sorted(d for d, row in table.items() if rel.x in row and rel.y in row)
    n = len(days)
    result: dict = {
        "id": rel.id,
        "x": rel.x,
        "y": rel.y,
        "x_label": rel.x_label,
        "y_label": rel.y_label,
        "timing": rel.timing,
        "n": n,
        "min_needed": MIN_PAIRS,
        "rho": None,
        "ci_low": None,
        "ci_high": None,
        "split": None,
        "points": [],
    }
    if n < MIN_PAIRS:
        result["status"] = "not_enough_data"
        result["summary"] = (
            f"Not enough data yet: {n} of the {MIN_PAIRS} days needed have both values."
        )
        return result

    x = np.array([table[d][rel.x] for d in days])
    y = np.array([table[d][rel.y] for d in days])
    result["points"] = [
        {"date": d.isoformat(), "x": float(a), "y": float(b)} for d, a, b in zip(days, x, y)
    ]
    rho = spearman(x, y)
    if rho is None:
        result["status"] = "not_enough_data"
        result["summary"] = (
            f"Cannot tell: one of the two values was the same on all {n} days, "
            "so there is nothing to compare."
        )
        return result

    n_eff = effective_sample_size(x, y)
    low, high = correlation_interval(rho, n_eff, CONFIDENCE)
    strict_low, strict_high = correlation_interval(rho, n_eff, 1 - (1 - CONFIDENCE) / n_tests)
    result.update(
        rho=round(rho, 3),
        ci_low=round(low, 3),
        ci_high=round(high, 3),
        effective_n=round(n_eff, 1),
        split=_median_split(rel, x, y),
    )

    excludes_zero = low > 0 or high < 0
    strict_excludes_zero = strict_low > 0 or strict_high < 0
    direction = "higher" if rho > 0 else "lower"
    if not excludes_zero:
        result["status"] = "no_clear_link"
        result["summary"] = (
            f"No clear link in {n} days. The data fits anything from "
            f"{_describe(low)} to {_describe(high)}."
        )
        return result

    if strict_excludes_zero and n >= EARLY_PAIRS:
        result["status"] = "consistent"
        lead = f"Consistent link over {n} days"
    else:
        result["status"] = "possible"
        lead = f"Possible link ({n} days)"
        if n < EARLY_PAIRS:
            lead += ", early"
    sentence = f"{lead}: {rel.x_label} goes with {direction} {rel.y_label} ({_strength(rho)})."
    split = result["split"]
    if split:
        sentence += (
            f" {rel.y_label.capitalize()} averaged {split['high_mean']:g} on days "
            f"{split['high_label']} versus {split['low_mean']:g} on days {split['low_label']}."
        )
    result["summary"] = sentence
    return result


def _describe(rho: float) -> str:
    if abs(rho) < 0.1:
        return "no link"
    sign = "positive" if rho > 0 else "negative"
    return f"a {_strength(rho)} {sign} link"


# --------------------------------------------------------------------------
# Descriptive summaries
# --------------------------------------------------------------------------
def streaks(days: set[date], today: date) -> dict:
    """Current and longest runs of consecutive logged days.

    The current streak survives until the end of today: if today is not
    logged yet, it is counted from yesterday.
    """
    longest = run = 0
    previous = None
    for d in sorted(days):
        run = run + 1 if previous is not None and d - previous == timedelta(days=1) else 1
        longest = max(longest, run)
        previous = d

    cursor = today if today in days else today - timedelta(days=1)
    current = 0
    while cursor in days:
        current += 1
        cursor -= timedelta(days=1)

    window = {today - timedelta(days=i) for i in range(30)}
    return {
        "current": current,
        "longest": longest,
        "logged_today": today in days,
        "logged_last_30": len(days & window),
    }


def _mean(values: list[float]) -> dict:
    return {"mean": round(float(np.mean(values)), 2) if values else None, "n": len(values)}


def averages(table: dict[date, dict[str, float]], today: date) -> dict:
    last_7 = {today - timedelta(days=i) for i in range(7)}
    prev_7 = {today - timedelta(days=i) for i in range(7, 14)}
    out = {}
    for key, label in METRICS.items():
        values = {d: row[key] for d, row in table.items() if key in row}
        out[key] = {
            "label": label,
            "overall": _mean(list(values.values())),
            "last_7": _mean([v for d, v in values.items() if d in last_7]),
            "prev_7": _mean([v for d, v in values.items() if d in prev_7]),
        }
    return out


def weekday_patterns(table: dict[date, dict[str, float]]) -> dict:
    out = {}
    for key, label in METRICS.items():
        buckets: list[list[float]] = [[] for _ in range(7)]
        for d, row in table.items():
            if key in row:
                buckets[d.weekday()].append(row[key])
        smallest = min(len(b) for b in buckets)
        out[key] = {
            "label": label,
            "enough_data": smallest >= MIN_PER_WEEKDAY,
            "min_per_weekday": MIN_PER_WEEKDAY,
            "days": [
                {"weekday": WEEKDAYS[i], **_mean(bucket)} for i, bucket in enumerate(buckets)
            ],
        }
    return out


CAVEATS = [
    "These are correlations in one person's diary, not experiments. A link can come from a "
    "third factor (a stressful week hurts both sleep and mood) or run the other way round.",
    f"Nothing is estimated from fewer than {MIN_PAIRS} days, and anything under {EARLY_PAIRS} "
    "days is marked early: small samples swing a lot.",
    "The ranges are widened for carry-over between days, and a link is only called consistent "
    f"if it survives a correction for testing {len(RELATIONSHIPS)} relationships at once. "
    "Expect a 'possible' link to appear by chance now and then.",
    "Weekday averages are descriptive only: differences between weekdays are not tested.",
]


def compute(entries: list[dict], meals: list[dict], today: date) -> dict:
    """Everything the Review tab shows, from plain dict rows."""
    table = _day_table(entries, meals)
    days = set(table)
    return {
        "today": today.isoformat(),
        "n_entries": len(days),
        "n_meals": len(meals),
        "first_date": min(days).isoformat() if days else None,
        "last_date": max(days).isoformat() if days else None,
        "streak": streaks(days, today),
        "averages": averages(table, today),
        "weekday": weekday_patterns(table),
        "relationships": [
            analyse_relationship(rel, table, len(RELATIONSHIPS)) for rel in RELATIONSHIPS
        ],
        "thresholds": {"min_pairs": MIN_PAIRS, "early_pairs": EARLY_PAIRS},
        "caveats": CAVEATS,
    }
