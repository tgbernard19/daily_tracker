"""Drive the Streamlit app, headless, against a real API server."""
import socket
import threading
import time
from datetime import date, timedelta
from datetime import time as time_of_day
from pathlib import Path

import pytest
import requests
import uvicorn
from streamlit.testing.v1 import AppTest

from scripts.seed_demo import make_bundle

APP = Path(__file__).resolve().parent.parent / "streamlit_app.py"


@pytest.fixture()
def api(db_path, monkeypatch):
    from app.main import app

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            requests.get(url + "/health", timeout=1)
            break
        except requests.RequestException:
            time.sleep(0.05)
    monkeypatch.setenv("DAILY_TRACKER_API_URL", url)
    yield url
    server.should_exit = True
    thread.join(timeout=5)


def run_app() -> AppTest:
    import streamlit as st

    st.cache_resource.clear()  # the cached client remembers the previous test's URL
    app = AppTest.from_file(str(APP), default_timeout=30).run()
    assert not app.exception, app.exception
    return app


def button(app: AppTest, label: str):
    return next(b for b in app.button if b.label == label)


def test_empty_app_renders(api):
    app = run_app()
    assert not app.error
    assert any("Nothing logged for this day yet" in c.value for c in app.caption)
    assert any("Nothing to review yet" in i.value for i in app.info)


def test_log_then_update_today(api):
    today = date.today()
    app = run_app()
    key = f"entry:{today}:"
    app.slider(key=key + "mood_score").set_value(9)
    app.time_input(key=key + "bed_time").set_value(time_of_day(22, 30))
    app.time_input(key=key + "wake_time").set_value(time_of_day(6, 0))
    app.text_area(key=key + "general_notes").set_value("From the UI test")
    app.run()
    assert any("7 h 30 min" in i.value for i in app.info)
    button(app, "Save entry").click().run()
    assert not app.exception and not app.error

    saved = requests.get(f"{api}/api/daily-entries/{today}").json()
    assert saved["mood_score"] == 9
    assert saved["sleep_duration_hours"] == 7.5
    assert saved["general_notes"] == "From the UI test"

    # The form now shows the saved day and offers to update it.
    assert app.slider(key=key + "mood_score").value == 9
    app.slider(key=key + "mood_score").set_value(4)
    button(app, "Update entry").click().run()
    assert requests.get(f"{api}/api/daily-entries/{today}").json()["mood_score"] == 4
    assert len(requests.get(f"{api}/api/daily-entries/{today}/history").json()) == 1


def test_untracked_sleep_is_saved_as_missing(api):
    today = date.today()
    app = run_app()
    app.toggle(key=f"entry:{today}:tracked").set_value(False).run()
    button(app, "Save entry").click().run()
    saved = requests.get(f"{api}/api/daily-entries/{today}").json()
    assert saved["bed_time"] is None and saved["sleep_quality"] is None


def test_add_a_meal(api):
    today = date.today()
    app = run_app()
    app.text_area(key="new_meal_desc").set_value("Lentil soup")
    app.selectbox(key="new_meal_type").set_value("dinner")
    button(app, "Add meal").click().run()
    assert not app.exception and not app.error
    meals = requests.get(f"{api}/api/meals", params={"day": str(today)}).json()
    assert [(m["meal_type"], m["description"]) for m in meals] == [("dinner", "Lentil soup")]


def test_review_with_data(api):
    bundle = make_bundle(days=120, end=date.today())
    requests.post(f"{api}/api/import", json=bundle).raise_for_status()
    app = run_app()
    assert not app.error
    labels = [m.label for m in app.metric]
    assert "Current streak" in labels and "Mood, last 7 days" in labels
    text = " ".join(m.value for m in app.markdown)
    assert "Consistent link" in text  # the demo data's planted effects
    assert "No clear link" in text


def test_review_with_little_data_claims_nothing(api):
    for i in range(5):
        day = date.today() - timedelta(days=i)
        requests.put(
            f"{api}/api/daily-entries/{day}",
            json={"mood_score": 5 + i, "energy_score": 5 + i, "productivity_score": 5,
                  "bed_time": "23:00", "wake_time": f"0{5 + i % 3}:00", "sleep_quality": 5 + i},
        ).raise_for_status()
    app = run_app()
    assert not app.error
    text = " ".join(m.value for m in app.markdown)
    assert "No links stand out from the noise so far." in text
    assert "Consistent link" not in text and "Possible link" not in text
    assert any("mostly noise" in w.value for w in app.warning)


def test_api_down_shows_a_clear_message(db_path, monkeypatch):
    monkeypatch.setenv("DAILY_TRACKER_API_URL", "http://127.0.0.1:9")
    app = run_app()
    assert any("Cannot reach the Daily Tracker API" in e.value for e in app.error)
