"""Daily Tracker: the Streamlit interface. Talks to the API in app/."""
from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta

import pandas as pd
import streamlit as st

from ui import charts
from ui.client import ApiClient, ApiError

st.set_page_config(page_title="Daily Tracker", page_icon="📊", layout="wide")

MEAL_TYPES = ["breakfast", "lunch", "dinner", "snack"]
SCORE_METRICS = {
    "mood_score": "Mood",
    "energy_score": "Energy",
    "productivity_score": "Productivity",
}
ALL_METRICS = {**SCORE_METRICS, "sleep_duration_hours": "Sleep (hours)", "sleep_quality": "Sleep quality"}
STATUS_BADGE = {
    "consistent": "✅ Consistent link",
    "possible": "🔎 Possible link",
    "no_clear_link": "➖ No clear link",
    "not_enough_data": "⏳ Not enough data yet",
}


@st.cache_resource
def get_client() -> ApiClient:
    return ApiClient()


def flash(message: str) -> None:
    st.session_state["flash"] = message


def show_flash() -> None:
    message = st.session_state.pop("flash", None)
    if message:
        st.success(message)


def parse_time(value: str | None, fallback: time) -> time:
    return time.fromisoformat(value) if value else fallback


def format_duration(hours: float) -> str:
    minutes = int(round(hours * 60))
    return f"{minutes // 60} h {minutes % 60:02d} min"


def clear_widget_state(prefix: str) -> None:
    for key in [k for k in st.session_state if isinstance(k, str) and k.startswith(prefix)]:
        del st.session_state[key]


# ---------------------------------------------------------------------------
# Daily entry
# ---------------------------------------------------------------------------
def entry_tab(api: ApiClient, today: date) -> None:
    day = st.date_input("Day", value=today, max_value=today, key="entry_day")
    entry = api.get_entry(day)
    k = f"entry:{day}:"  # widget keys are per day, so each day shows its own values

    if entry:
        saved = datetime.fromisoformat(entry["updated_at"]).strftime("%b %d at %H:%M")
        st.caption(f"You already logged this day (last saved {saved}). Saving again updates it.")
    else:
        st.caption("Nothing logged for this day yet.")

    def score(label: str, field: str, help_text: str | None = None) -> int:
        return st.slider(label, 1, 10, (entry or {}).get(field) or 5, key=k + field, help=help_text)

    def notes(label: str, field: str) -> str:
        return st.text_area(label, (entry or {}).get(field) or "", key=k + field, height=80)

    left, right = st.columns(2)
    with left:
        st.subheader("Mood")
        mood = score("How was your mood?", "mood_score")
        mood_notes = notes("Notes about your mood", "mood_elaboration")
    with right:
        st.subheader("Energy")
        energy = score("Energy level", "energy_score")
        energy_notes = notes("Notes about your energy", "energy_elaboration")

    st.subheader("Last night's sleep")
    tracked = st.toggle(
        "I know when I went to bed and woke up",
        value=entry is None or entry.get("bed_time") is not None,
        key=k + "tracked",
    )
    bed = wake = quality = None
    if tracked:
        c1, c2, c3 = st.columns(3)
        with c1:
            bed = st.time_input(
                "Went to bed",
                parse_time((entry or {}).get("bed_time"), time(23, 0)),
                step=300,
                key=k + "bed_time",
                help="Usually the evening before this day.",
            )
        with c2:
            wake = st.time_input(
                "Woke up",
                parse_time((entry or {}).get("wake_time"), time(7, 0)),
                step=300,
                key=k + "wake_time",
            )
        with c3:
            quality = score("Sleep quality", "sleep_quality")
        hours = ((wake.hour * 60 + wake.minute) - (bed.hour * 60 + bed.minute)) % (24 * 60) / 60
        if hours == 0 or hours > 18:
            st.warning(
                f"Bed at {bed:%H:%M} and up at {wake:%H:%M} would be "
                f"{format_duration(hours or 24)} of sleep. Are the two swapped?"
            )
        else:
            st.info(f"That is **{format_duration(hours)}** of sleep.")
    sleep_notes = notes("Notes about your sleep", "sleep_notes")

    st.subheader("Productivity")
    productivity = score("How productive were you?", "productivity_score")
    productivity_notes = notes("Notes about your productivity", "productivity_elaboration")

    st.subheader("Anything else")
    general = notes("General notes", "general_notes")

    if st.button("Save entry" if not entry else "Update entry", type="primary", key=k + "save"):
        payload = {
            "mood_score": mood,
            "energy_score": energy,
            "productivity_score": productivity,
            "mood_elaboration": mood_notes,
            "energy_elaboration": energy_notes,
            "productivity_elaboration": productivity_notes,
            "general_notes": general,
            "bed_time": bed.strftime("%H:%M") if bed else None,
            "wake_time": wake.strftime("%H:%M") if wake else None,
            "sleep_quality": quality,
            "sleep_notes": sleep_notes,
        }
        try:
            api.save_entry(day, payload)
        except ApiError as exc:
            st.error(f"Not saved: {exc}")
        else:
            flash(f"Saved your entry for {day:%A, %B %d}.")
            st.rerun()

    history = api.entry_history(day)
    if entry or history:
        with st.expander("History and delete"):
            if history:
                st.write("Earlier versions of this day, newest first:")
                rows = [
                    {
                        "Replaced": datetime.fromisoformat(h["replaced_at"]).strftime("%Y-%m-%d %H:%M"),
                        "What happened": "Deleted" if h["action"] == "delete" else "Edited",
                        "Mood": h["snapshot"]["mood_score"],
                        "Energy": h["snapshot"]["energy_score"],
                        "Productivity": h["snapshot"]["productivity_score"],
                        "Bed": (h["snapshot"].get("bed_time") or "")[:5],
                        "Woke": (h["snapshot"].get("wake_time") or "")[:5],
                        "Sleep quality": h["snapshot"].get("sleep_quality"),
                        "General notes": h["snapshot"].get("general_notes") or "",
                    }
                    for h in history
                ]
                st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
            else:
                st.write("This entry has not been edited.")
            if entry:
                sure = st.checkbox("Yes, delete this day's entry", key=k + "confirm_delete")
                if st.button("Delete entry", disabled=not sure, key=k + "delete"):
                    api.delete_entry(day)
                    clear_widget_state(k)
                    flash(
                        f"Deleted the entry for {day:%A, %B %d}. "
                        "Its last values are kept in that day's history."
                    )
                    st.rerun()


# ---------------------------------------------------------------------------
# Meals
# ---------------------------------------------------------------------------
def meals_tab(api: ApiClient, today: date) -> None:
    day = st.date_input("Day", value=today, max_value=today, key="meal_day")
    meals = api.list_meals(day)

    st.subheader(f"Meals on {day:%A, %B %d}")
    if not meals:
        st.caption("No meals logged for this day.")
    for meal in meals:
        score = meal["satisfaction_score"]
        title = f"{meal['meal_time'][:5]} · {meal['meal_type'].capitalize()} · {meal['description'][:60]}"
        if score:
            title += f" · {score}/10"
        with st.expander(title):
            k = f"meal:{meal['id']}:"
            with st.form(k + "form"):
                c1, c2 = st.columns(2)
                meal_type = c1.selectbox(
                    "Meal", MEAL_TYPES, index=MEAL_TYPES.index(meal["meal_type"]),
                    format_func=str.capitalize, key=k + "type",
                )
                meal_time = c2.time_input(
                    "Time", time.fromisoformat(meal["meal_time"]), step=300, key=k + "time"
                )
                description = st.text_area("What did you eat?", meal["description"], key=k + "desc")
                satisfaction = st.slider("Satisfaction", 1, 10, score or 5, key=k + "score")
                save_col, delete_col = st.columns(2)
                save = save_col.form_submit_button("Save changes", type="primary")
                delete = delete_col.form_submit_button("Delete meal")
            if save:
                try:
                    api.update_meal(
                        meal["id"],
                        {
                            "meal_date": str(day),
                            "meal_time": meal_time.strftime("%H:%M"),
                            "meal_type": meal_type,
                            "description": description,
                            "satisfaction_score": satisfaction,
                        },
                    )
                except ApiError as exc:
                    st.error(f"Not saved: {exc}")
                else:
                    flash("Meal updated.")
                    st.rerun()
            if delete:
                api.delete_meal(meal["id"])
                flash("Meal deleted.")
                st.rerun()

    st.subheader("Add a meal")
    with st.form("add_meal", clear_on_submit=True):
        c1, c2 = st.columns(2)
        meal_type = c1.selectbox("Meal", MEAL_TYPES, format_func=str.capitalize, key="new_meal_type")
        meal_time = c2.time_input("Time", time(12, 0), step=300, key="new_meal_time")
        description = st.text_area("What did you eat?", key="new_meal_desc")
        satisfaction = st.slider("How satisfied were you?", 1, 10, 5, key="new_meal_score")
        submitted = st.form_submit_button("Add meal", type="primary")
    if submitted:
        if not description.strip():
            st.error("Describe the meal before adding it.")
        else:
            try:
                api.add_meal(
                    {
                        "meal_date": str(day),
                        "meal_time": meal_time.strftime("%H:%M"),
                        "meal_type": meal_type,
                        "description": description,
                        "satisfaction_score": satisfaction,
                    }
                )
            except ApiError as exc:
                st.error(f"Not saved: {exc}")
            else:
                flash(f"Added {meal_type} for {day:%A, %B %d}.")
                st.rerun()


# ---------------------------------------------------------------------------
# Review
# ---------------------------------------------------------------------------
def review_tab(api: ApiClient, today: date) -> None:
    insights = api.insights(today)
    if insights["n_entries"] == 0:
        st.info("Nothing to review yet. Log your first day on the Daily entry tab.")
        return
    frame = charts.entries_frame(api.list_entries())

    # Headline numbers
    streak = insights["streak"]
    tiles = st.columns(5)
    tiles[0].metric(
        "Current streak",
        f"{streak['current']} day{'s' if streak['current'] != 1 else ''}",
        help="Consecutive days logged. Today only counts against you once it is over.",
    )
    tiles[1].metric("Longest streak", f"{streak['longest']} day{'s' if streak['longest'] != 1 else ''}")
    tiles[2].metric("Logged, last 30 days", f"{streak['logged_last_30']} of 30")
    for tile, key in zip(tiles[3:], ("mood_score", "sleep_duration_hours")):
        avg = insights["averages"][key]
        last, prev = avg["last_7"], avg["prev_7"]
        unit = " h" if key == "sleep_duration_hours" else ""
        label = f"{avg['label'].replace(' (hours)', '')}, last 7 days"
        if last["n"] == 0:
            tile.metric(label, "–", help="No days logged in the last 7.")
            continue
        # A change is only shown when both weeks have enough days to mean something.
        delta = None
        if last["n"] >= 4 and prev["n"] >= 4:
            delta = f"{last['mean'] - prev['mean']:+.1f}{unit} vs the 7 days before"
        tile.metric(label, f"{last['mean']:.1f}{unit}", delta=delta, help=f"Average of {last['n']} logged days.")

    # Trends
    st.subheader("Trends")
    span = st.segmented_control(
        "Period", ["30 days", "90 days", "All"], default="90 days", key="trend_span"
    ) or "90 days"
    shown = frame
    if span != "All":
        cutoff = pd.Timestamp(today) - pd.Timedelta(days=int(span.split()[0]) - 1)
        shown = frame[frame["entry_date"] >= cutoff]
    if shown.empty:
        st.caption(f"No entries in the last {span}.")
    else:
        st.caption("Dots are single days; the line is the 7-day average, drawn where at least 4 of the 7 days were logged.")
        for column, label in ALL_METRICS.items():
            if shown[column].notna().sum() == 0:
                continue
            st.altair_chart(
                charts.trend_chart(shown, column, label, is_score=column != "sleep_duration_hours"),
                width="stretch",
            )
        with st.expander("Show these days as a table"):
            table = shown[["entry_date", *ALL_METRICS, "bed_time", "wake_time"]].copy()
            table["entry_date"] = table["entry_date"].dt.date
            st.dataframe(
                table.rename(columns={"entry_date": "Date", "bed_time": "Bed", "wake_time": "Woke", **ALL_METRICS}),
                hide_index=True,
                width="stretch",
            )

    # Weekdays
    st.subheader("By day of the week")
    metric = st.selectbox("Measure", list(ALL_METRICS), format_func=ALL_METRICS.get, key="weekday_metric")
    pattern = insights["weekday"][metric]
    if all(d["n"] == 0 for d in pattern["days"]):
        st.caption("No data for this measure yet.")
    else:
        if not pattern["enough_data"]:
            fewest = min(d["n"] for d in pattern["days"])
            st.warning(
                f"Some weekdays have only {fewest} logged day{'s' if fewest != 1 else ''} "
                f"(at least {pattern['min_per_weekday']} each is a sensible minimum). "
                "Differences here are mostly noise for now."
            )
        st.altair_chart(
            charts.weekday_chart(pattern["days"], pattern["label"], is_score=metric != "sleep_duration_hours"),
            width="stretch",
        )
        st.caption("Descriptive only: differences between weekdays are not tested. Hover a bar for the number of days behind it.")

    # Relationships
    st.subheader("What goes with what")
    relationships = insights["relationships"]
    found = [r for r in relationships if r["status"] in ("consistent", "possible")]
    found.sort(key=lambda r: (r["status"] != "consistent", -abs(r["rho"])))
    unclear = [r for r in relationships if r["status"] == "no_clear_link"]
    waiting = [r for r in relationships if r["status"] == "not_enough_data"]

    with st.expander("How to read this section", expanded=not found):
        for caveat in insights["caveats"]:
            st.markdown(f"- {caveat}")

    if not found:
        st.write("No links stand out from the noise so far.")
    for rel in found:
        with st.container(border=True):
            st.markdown(f"**{STATUS_BADGE[rel['status']]}** · {rel['x_label']} → {rel['y_label']}")
            st.write(rel["summary"])
            st.caption(
                f"Rank correlation {rel['rho']:+.2f}, plausible range {rel['ci_low']:+.2f} to "
                f"{rel['ci_high']:+.2f}. Compared: {rel['timing']}."
            )
            st.altair_chart(charts.relationship_chart(rel), width="stretch")
            if rel["split"]:
                st.caption(f"Dashed line: your typical value ({rel['split']['threshold_label']}).")

    if unclear:
        st.markdown("**No clear link**")
        for rel in unclear:
            st.markdown(f"- {rel['x_label'].capitalize()} → {rel['y_label']}: {rel['summary']}")
    if waiting:
        st.markdown("**Waiting for more data**")
        for rel in waiting:
            st.progress(
                min(rel["n"] / rel["min_needed"], 1.0),
                text=f"{rel['x_label'].capitalize()} → {rel['y_label']}: {rel['summary']}",
            )


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
def data_tab(api: ApiClient, today: date) -> None:
    st.subheader("Export")
    st.write("Your data is yours. The JSON file is a full backup that the import below accepts.")
    bundle = api.export()
    st.caption(f"{len(bundle['entries'])} entries and {len(bundle['meals'])} meals.")
    c1, c2, c3 = st.columns(3)
    c1.download_button(
        "Download everything (JSON)",
        json.dumps(bundle, indent=2),
        file_name=f"daily-tracker-{today}.json",
        mime="application/json",
    )
    c2.download_button(
        "Entries (CSV)",
        pd.DataFrame(bundle["entries"]).to_csv(index=False),
        file_name=f"daily-tracker-entries-{today}.csv",
        mime="text/csv",
        disabled=not bundle["entries"],
    )
    c3.download_button(
        "Meals (CSV)",
        pd.DataFrame(bundle["meals"]).to_csv(index=False),
        file_name=f"daily-tracker-meals-{today}.csv",
        mime="text/csv",
        disabled=not bundle["meals"],
    )

    st.subheader("Import")
    st.write("Merge a JSON export into this database. Importing never deletes anything.")
    upload = st.file_uploader("Daily Tracker JSON export", type=["json"], key="import_file")
    overwrite = st.checkbox(
        "Replace days I have already logged with the file's version "
        "(the current values stay in each day's history)",
        key="import_overwrite",
    )
    if upload is not None and st.button("Import", type="primary", key="import_button"):
        try:
            incoming = json.loads(upload.getvalue().decode("utf-8"))
            if not isinstance(incoming, dict):
                raise ValueError("expected a JSON object")
            result = api.import_bundle(incoming, "overwrite" if overwrite else "skip")
        except (ValueError, UnicodeDecodeError) as exc:
            st.error(f"That file is not a Daily Tracker export: {exc}")
        except ApiError as exc:
            st.error(f"Nothing was imported: {exc}")
        else:
            st.success(
                f"Entries: {result['entries_added']} added, {result['entries_updated']} replaced, "
                f"{result['entries_skipped']} left alone. Meals: {result['meals_added']} added, "
                f"{result['meals_skipped']} already there."
            )


def main() -> None:
    st.title("Daily Tracker 📊")
    api = get_client()
    today = date.today()
    show_flash()
    tabs = st.tabs(["Daily entry", "Meals", "Review", "Data"])
    for tab, render in zip(tabs, (entry_tab, meals_tab, review_tab, data_tab)):
        with tab:
            try:
                render(api, today)
            except ApiError as exc:
                st.error(str(exc))


main()
