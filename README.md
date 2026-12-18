# Daily Tracker

A personal, single-user daily log: mood, energy, productivity, sleep and meals,
with a Review page that shows trends and tells you which patterns in your data
are worth believing yet.

Everything stays on your machine, in one SQLite file.

![A relationship on the Review tab, shown on invented demo data](docs/review.png)

## Quick start

Needs Python 3.10 or newer.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

`run.py` starts the API on port 8000 and the app on port 8501, and opens the
app in your browser. Ctrl+C stops both.

To look around before you have data of your own, make a database of invented
data and open the app on it:

```bash
python -m scripts.seed_demo            # writes demo.db
DAILY_TRACKER_DB=demo.db python run.py
```

## Using it

| Tab | What it does |
|---|---|
| **Daily entry** | One entry per day. Pick any past day to fill it in or correct it; saving again updates that day and keeps the earlier version in its history. |
| **Meals** | Any number of meals per day, with time and a 1-10 satisfaction score. Meals do not need a daily entry to exist first. |
| **Review** | Streaks, 7-day averages, trends, weekday averages, and tested relationships. |
| **Data** | Download everything as JSON or CSV, and import a JSON export. |

### How sleep is recorded

A day's entry describes **last night's sleep**: when you went to bed (usually
the evening before) and when you woke up that morning. Only clock times are
stored and the duration is worked out around midnight, so bed 23:00 and up
07:00 is 8 hours, and bed 01:00 and up 07:00 is 6. Sleep is optional: turn the
toggle off on days you did not track it, and nothing is recorded.

### What the Review tab will and will not claim

One person's diary is a small, noisy sample, and comparing many things at once
makes coincidences look like findings. The Review tab is built to resist that:

- It tests a fixed list of 12 relationships (for example sleep duration and
  energy, or the time of your last meal and the following night's sleep
  quality) rather than every possible pair.
- It says nothing about a relationship until 14 days have both values, and
  marks anything under 30 days as early.
- Each result is a Spearman rank correlation with a 95% range. The range is
  widened to allow for good and bad days coming in runs.
- **Possible link** means the range excludes zero. **Consistent link** means
  it still does after correcting for the 12 comparisons, with at least 30 days.
  On pure noise, a "possible" link shows up for roughly 1 relationship in 20;
  the test suite checks this.
- Weekday averages are descriptive only, with a warning while any weekday has
  fewer than 3 logged days.

Even a consistent link is a correlation, not proof of cause. The details and
reasoning are in the docstring of `app/insights.py`.

## Configuration

| Environment variable | Default | Meaning |
|---|---|---|
| `DAILY_TRACKER_DB` | `daily_tracker.db` in this folder | Database file (or a full SQLAlchemy URL) |
| `DAILY_TRACKER_API_URL` | `http://localhost:8000` | Where the app finds the API |
| `API_PORT`, `UI_PORT` | `8000`, `8501` | Ports used by `run.py` |

To run the two halves yourself instead of using `run.py`:

```bash
uvicorn app.main:app --port 8000
streamlit run streamlit_app.py
```

The API has interactive documentation at http://localhost:8000/docs.

## Layout

```
app/
  main.py            FastAPI application; upgrades the database on start
  api/               entries, meals, export/import/insights routes
  models.py          database tables
  schemas.py         request and response shapes, validation
  insights.py        the statistics behind the Review tab
  sleep.py           clock-time arithmetic
  migrate.py         runs the Alembic migrations
migrations/          Alembic migrations
ui/                  API client and charts used by the Streamlit app
streamlit_app.py     the interface
scripts/seed_demo.py invented data for trying the app
tests/               API, statistics, migration and UI tests
run.py               starts API and app together
```

## Development

```bash
pip install -r requirements-dev.txt
pytest
```

The UI tests start a real API server on a free port and drive the Streamlit
app headlessly against it.

### Changing the database

The schema is managed by Alembic and upgraded automatically when the API
starts. After editing `app/models.py`:

```bash
alembic revision --autogenerate -m "describe the change"
```

A test fails if the models and migrations drift apart.

A database created by the original prototype (before migrations existed) is
adopted on first start: its entries and meals are copied into the new tables,
keeping the latest entry where a day had several. Back the file up first.

## API in brief

| Method and path | Purpose |
|---|---|
| `GET /api/daily-entries?start=&end=` | List entries |
| `GET /api/daily-entries/{date}` | Read one day |
| `PUT /api/daily-entries/{date}` | Create or update a day (201 or 200) |
| `DELETE /api/daily-entries/{date}` | Delete a day (its values stay in the history) |
| `GET /api/daily-entries/{date}/history` | Earlier versions of a day |
| `GET /api/meals?day=` / `POST /api/meals` | List and add meals |
| `PUT` / `DELETE /api/meals/{id}` | Change or remove a meal |
| `GET /api/insights?today=` | Everything on the Review tab |
| `GET /api/export` / `POST /api/import?on_conflict=skip\|overwrite` | Backup and restore |

There is no login: the API is meant to listen on localhost only, which is what
`run.py` does.
