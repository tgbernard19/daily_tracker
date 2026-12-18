"""Charts for the Review tab.

One hue throughout (there is never more than one series per chart), thin
marks, and no dual axes: measures on different scales get their own chart.
"""
from __future__ import annotations

import altair as alt
import pandas as pd

SERIES = "#257de0"
REFERENCE = "#808080"
WEEKDAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

SCORE_SCALE = alt.Scale(domain=[1, 10], nice=False)


def entries_frame(entries: list[dict]) -> pd.DataFrame:
    frame = pd.DataFrame(entries)
    if frame.empty:
        return frame
    frame["entry_date"] = pd.to_datetime(frame["entry_date"])
    return frame.sort_values("entry_date").reset_index(drop=True)


def with_rolling_mean(frame: pd.DataFrame, column: str, window: int = 7) -> pd.DataFrame:
    """Daily values plus a ``window``-day average over calendar days.

    Unlogged days stay missing rather than being filled in, and the average is
    only drawn where at least four of the seven days have a value.
    """
    series = frame.set_index("entry_date")[column].astype("float")
    daily = series.reindex(pd.date_range(series.index.min(), series.index.max(), freq="D"))
    out = pd.DataFrame({"value": daily})
    out["average"] = daily.rolling(window, min_periods=4).mean().round(2)
    out.index.name = "date"
    return out.reset_index()


def trend_chart(frame: pd.DataFrame, column: str, label: str, is_score: bool) -> alt.Chart:
    data = with_rolling_mean(frame, column)
    if is_score:
        y_scale = SCORE_SCALE
    else:  # explicit limits, so a single logged day still gets a sensible axis
        low, high = data["value"].min(), data["value"].max()
        y_scale = alt.Scale(domain=[float(low) - 0.5, float(high) + 0.5], nice=True)
    x = alt.X("date:T", title=None, axis=alt.Axis(format="%b %d", labelFlush=True, tickCount=6))
    tooltip = [
        alt.Tooltip("date:T", title="Date", format="%a %b %d, %Y"),
        alt.Tooltip("value:Q", title=label, format=".1f" if not is_score else "d"),
        alt.Tooltip("average:Q", title="7-day average", format=".1f"),
    ]
    base = alt.Chart(data)
    dots = base.mark_circle(size=28, color=SERIES, opacity=0.35).encode(
        x=x,
        y=alt.Y("value:Q", title=label, scale=y_scale, axis=alt.Axis(format="d" if is_score else ".1f")),
        tooltip=tooltip,
    )
    line = base.mark_line(color=SERIES, strokeWidth=2, strokeJoin="round", strokeCap="round").encode(
        x=x,
        y=alt.Y("average:Q", title=label, scale=y_scale, axis=alt.Axis(format="d" if is_score else ".1f")),
        tooltip=tooltip,
    )
    return (dots + line).properties(height=170)


def weekday_chart(days: list[dict], label: str, is_score: bool) -> alt.Chart:
    data = pd.DataFrame(days).dropna(subset=["mean"])
    y_scale = alt.Scale(domain=[0, 10]) if is_score else alt.Scale(zero=True)
    return (
        alt.Chart(data)
        .mark_bar(color=SERIES, size=24, cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
        .encode(
            x=alt.X("weekday:N", sort=WEEKDAY_ORDER, title=None, axis=alt.Axis(labelAngle=0)),
            y=alt.Y("mean:Q", title=f"Average {label.lower()}", scale=y_scale),
            tooltip=[
                alt.Tooltip("weekday:N", title="Day"),
                alt.Tooltip("mean:Q", title=f"Average {label.lower()}", format=".2f"),
                alt.Tooltip("n:Q", title="Days logged"),
            ],
        )
        .properties(height=220)
    )


# Vega expressions turning the stored numbers back into clock times on an axis.
_CLOCK = (
    "(floor(({v}) % 24) < 10 ? '0' : '') + floor(({v}) % 24) + ':' + "
    "(round((({v}) % 1) * 60) < 10 ? '0' : '') + round((({v}) % 1) * 60)"
)
X_AXIS = {
    "sleep_duration_hours": ("Sleep duration (hours)", None),
    "sleep_quality": ("Sleep quality (1-10)", None),
    "bedtime": ("Bedtime", _CLOCK.format(v="datum.value + 12")),
    "last_meal_prev": ("Time of the previous day's last meal", _CLOCK.format(v="datum.value")),
    "meal_to_bed_gap": ("Hours between last meal and bed", None),
    "meal_satisfaction": ("Average meal satisfaction (1-10)", None),
}
Y_AXIS = {
    "mood_score": "Mood (1-10)",
    "energy_score": "Energy (1-10)",
    "productivity_score": "Productivity (1-10)",
    "sleep_quality": "Sleep quality (1-10)",
    "sleep_duration_hours": "Sleep duration (hours)",
}


def relationship_chart(rel: dict) -> alt.Chart:
    """Every day as a dot, with the typical-value split marked."""
    data = pd.DataFrame(rel["points"])
    data["date"] = pd.to_datetime(data["date"])
    x_title, label_expr = X_AXIS[rel["x"]]
    axis_options = dict(tickCount=8, grid=False)
    if label_expr:  # clock times: keep ticks on whole and half hours
        axis_options.update(labelExpr=label_expr, tickMinStep=0.5)
    axis = alt.Axis(**axis_options)
    y_is_score = rel["y"] != "sleep_duration_hours"
    points = (
        alt.Chart(data)
        .mark_circle(size=70, color=SERIES, opacity=0.45, stroke="white", strokeWidth=1)
        .encode(
            x=alt.X("x:Q", title=x_title, scale=alt.Scale(zero=False), axis=axis),
            y=alt.Y(
                "y:Q",
                title=Y_AXIS[rel["y"]],
                scale=SCORE_SCALE if y_is_score else alt.Scale(zero=False),
            ),
            tooltip=[
                alt.Tooltip("date:T", title="Date", format="%a %b %d, %Y"),
                alt.Tooltip("x:Q", title=x_title, format=".2f"),
                alt.Tooltip("y:Q", title=Y_AXIS[rel["y"]], format=".1f"),
            ],
        )
    )
    layers = [points]
    split = rel.get("split")
    if split:
        rule = (
            alt.Chart(pd.DataFrame({"x": [split["threshold"]]}))
            .mark_rule(color=REFERENCE, strokeDash=[6, 4], strokeWidth=1.5)
            .encode(x="x:Q")
        )
        layers.insert(0, rule)
    return alt.layer(*layers).properties(height=260)
