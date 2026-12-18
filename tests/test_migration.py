"""The first migration must adopt a database made by the original prototype."""
import sqlite3

from sqlalchemy import create_engine, inspect, text

from app.migrate import upgrade_database

LEGACY_SCHEMA = """
CREATE TABLE users (id INTEGER NOT NULL, email VARCHAR, hashed_password VARCHAR,
    is_active BOOLEAN, PRIMARY KEY (id));
CREATE INDEX ix_users_id ON users (id);
CREATE TABLE daily_entries (id INTEGER NOT NULL, user_id INTEGER, date DATETIME,
    mood_score INTEGER, energy_score INTEGER, productivity_score INTEGER,
    mood_elaboration TEXT, energy_elaboration TEXT, productivity_elaboration TEXT,
    general_notes TEXT, sleep_time DATETIME, wake_time DATETIME, sleep_quality INTEGER,
    sleep_notes TEXT, PRIMARY KEY (id), FOREIGN KEY(user_id) REFERENCES users (id));
CREATE INDEX ix_daily_entries_id ON daily_entries (id);
CREATE TABLE meal_entries (id INTEGER NOT NULL, daily_entry_id INTEGER, meal_type VARCHAR,
    time DATETIME, description TEXT, satisfaction_score INTEGER, PRIMARY KEY (id),
    FOREIGN KEY(daily_entry_id) REFERENCES daily_entries (id));
CREATE INDEX ix_meal_entries_id ON meal_entries (id);
"""


def _legacy_db(path, entries, meals=()):
    con = sqlite3.connect(path)
    con.executescript(LEGACY_SCHEMA)
    con.executemany(
        "INSERT INTO daily_entries (id, date, mood_score, energy_score, productivity_score,"
        " general_notes, sleep_time, wake_time, sleep_quality) VALUES (?,?,?,?,?,?,?,?,?)",
        entries,
    )
    con.executemany(
        "INSERT INTO meal_entries (daily_entry_id, meal_type, time, description,"
        " satisfaction_score) VALUES (?,?,?,?,?)",
        meals,
    )
    con.commit()
    con.close()


def test_fresh_database(tmp_path):
    url = f"sqlite:///{tmp_path / 'new.db'}"
    upgrade_database(url)
    upgrade_database(url)  # running again is a no-op
    tables = set(inspect(create_engine(url)).get_table_names())
    assert {"daily_entries", "meal_entries", "entry_revisions", "alembic_version"} <= tables


def test_models_match_the_migrations(tmp_path):
    """Fails if a model changes without a new migration."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from app import models  # noqa: F401
    from app.database import Base

    url = f"sqlite:///{tmp_path / 'new.db'}"
    upgrade_database(url)
    with create_engine(url).connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []


def test_prototype_data_is_carried_over(tmp_path):
    path = tmp_path / "old.db"
    _legacy_db(
        path,
        entries=[
            # Two entries on one day: the later one wins.
            (1, "2024-12-01 09:00:00.000000", 3, 3, 3, "first try", None, None, None),
            (2, "2024-12-01 21:30:00.123456", 7, 6, 8, "evening", "2024-12-01 23:15:00",
             "2024-12-02 07:00:00", 8),
            # The notebook stored the same "now" for sleep and wake: not real sleep data.
            (3, "2024-12-02 20:00:00", 5, 5, 5, None, "2024-12-02 20:00:00",
             "2024-12-02 20:00:00", 5),
        ],
        meals=[(2, "Lunch", "2024-12-01 12:30:00", "Soup", 7)],
    )
    url = f"sqlite:///{path}"
    upgrade_database(url)

    engine = create_engine(url)
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT * FROM daily_entries ORDER BY entry_date")).mappings().all()
        meals = conn.execute(text("SELECT * FROM meal_entries")).mappings().all()
    assert [r["entry_date"] for r in rows] == ["2024-12-01", "2024-12-02"]
    assert rows[0]["mood_score"] == 7 and rows[0]["general_notes"] == "evening"
    assert rows[0]["bed_time"].startswith("23:15") and rows[0]["wake_time"].startswith("07:00")
    assert rows[1]["bed_time"] is None and rows[1]["wake_time"] is None
    assert meals[0]["meal_date"] == "2024-12-01" and meals[0]["meal_type"] == "lunch"

    tables = set(inspect(engine).get_table_names())
    assert not {"legacy_daily_entries", "legacy_meal_entries", "users"} & tables


def test_rows_that_cannot_be_copied_are_not_deleted(tmp_path):
    path = tmp_path / "old.db"
    _legacy_db(
        path,
        entries=[
            (1, "2024-12-01 09:00:00", 7, 6, 8, None, None, None, None),
            (2, "2024-12-02 09:00:00", None, 6, 8, "no mood score", None, None, None),
        ],
    )
    url = f"sqlite:///{path}"
    upgrade_database(url)
    engine = create_engine(url)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM daily_entries")).scalar() == 1
        assert conn.execute(text("SELECT COUNT(*) FROM legacy_daily_entries")).scalar() == 2


def test_api_starts_on_a_prototype_database(db_path):
    from fastapi.testclient import TestClient

    from app.main import app

    _legacy_db(db_path, entries=[(1, "2024-12-01 09:00:00", 7, 6, 8, None, None, None, None)])
    with TestClient(app) as client:
        entries = client.get("/api/daily-entries").json()
    assert [e["entry_date"] for e in entries] == ["2024-12-01"]
