"""Initial schema, adopting data from the pre-migration prototype if present.

Revision ID: 0001
Revises:
Create Date: 2026-12-18
"""
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def _score(col: str, nullable: bool = False) -> sa.CheckConstraint:
    rule = f"{col} BETWEEN 1 AND 10"
    if nullable:
        rule = f"{col} IS NULL OR ({rule})"
    return sa.CheckConstraint(rule, name=f"ck_{col}_range")


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    # The prototype created its tables directly, with a `date` DATETIME column
    # and no one-entry-per-day rule. Move those tables aside, build the new
    # ones, then copy the old rows across.
    legacy = "daily_entries" in tables and "date" in {
        c["name"] for c in inspector.get_columns("daily_entries")
    }
    if legacy:
        op.rename_table("daily_entries", "legacy_daily_entries")
        if "meal_entries" in tables:
            op.rename_table("meal_entries", "legacy_meal_entries")
        for name in ("ix_daily_entries_id", "ix_meal_entries_id"):
            op.execute(f"DROP INDEX IF EXISTS {name}")

    op.create_table(
        "daily_entries",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("entry_date", sa.Date, nullable=False, unique=True),
        sa.Column("mood_score", sa.Integer, nullable=False),
        sa.Column("energy_score", sa.Integer, nullable=False),
        sa.Column("productivity_score", sa.Integer, nullable=False),
        sa.Column("mood_elaboration", sa.Text),
        sa.Column("energy_elaboration", sa.Text),
        sa.Column("productivity_elaboration", sa.Text),
        sa.Column("general_notes", sa.Text),
        sa.Column("bed_time", sa.Time),
        sa.Column("wake_time", sa.Time),
        sa.Column("sleep_quality", sa.Integer),
        sa.Column("sleep_notes", sa.Text),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
        _score("mood_score"),
        _score("energy_score"),
        _score("productivity_score"),
        _score("sleep_quality", nullable=True),
    )
    op.create_table(
        "entry_revisions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("entry_date", sa.Date, nullable=False),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("replaced_at", sa.DateTime, nullable=False),
        sa.Column("snapshot", sa.Text, nullable=False),
    )
    op.create_index("ix_entry_revisions_entry_date", "entry_revisions", ["entry_date"])
    op.create_table(
        "meal_entries",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("meal_date", sa.Date, nullable=False),
        sa.Column("meal_time", sa.Time, nullable=False),
        sa.Column("meal_type", sa.String(16), nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("satisfaction_score", sa.Integer),
        sa.Column("created_at", sa.DateTime, nullable=False),
        _score("satisfaction_score", nullable=True),
    )
    op.create_index("ix_meal_entries_meal_date", "meal_entries", ["meal_date"])

    if legacy:
        skipped = _copy_legacy_rows(bind, has_meals="meal_entries" in tables)
        # Rows that could not be carried over (no date, or a missing score) are
        # not thrown away: in that case the legacy_* tables are left in place.
        if not skipped:
            if "meal_entries" in tables:
                op.drop_table("legacy_meal_entries")
            op.drop_table("legacy_daily_entries")
        # The prototype's login table was never used; drop it only if empty.
        if "users" in tables and bind.execute(sa.text("SELECT COUNT(*) FROM users")).scalar() == 0:
            op.drop_table("users")


def _dt(value) -> datetime | None:
    if value is None or isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def _valid_score(value) -> bool:
    return isinstance(value, int) and 1 <= value <= 10


def _copy_legacy_rows(bind, has_meals: bool) -> int:
    """Copy prototype rows into the new tables. Returns how many were left behind."""
    meta = sa.MetaData()
    entries = sa.Table("daily_entries", meta, autoload_with=bind)
    meals = sa.Table("meal_entries", meta, autoload_with=bind)
    now = datetime.now().replace(microsecond=0)

    # The prototype allowed several entries a day; the newest one wins.
    skipped = 0
    by_date: dict = {}
    date_of_legacy_id: dict = {}
    rows = bind.execute(sa.text("SELECT * FROM legacy_daily_entries ORDER BY id")).mappings()
    for row in rows:
        stamp = _dt(row["date"]) or _dt(row["wake_time"])
        if stamp is None or not all(
            _valid_score(row[k]) for k in ("mood_score", "energy_score", "productivity_score")
        ):
            skipped += 1
            continue
        day = stamp.date()
        date_of_legacy_id[row["id"]] = day
        bed, wake = _dt(row["sleep_time"]), _dt(row["wake_time"])
        bed_t = bed.time().replace(second=0, microsecond=0) if bed else None
        wake_t = wake.time().replace(second=0, microsecond=0) if wake else None
        if bed_t is None or wake_t is None or bed_t == wake_t:
            bed_t = wake_t = None  # the prototype notebook stored "now" for both
        by_date[day] = dict(
            entry_date=day,
            mood_score=row["mood_score"],
            energy_score=row["energy_score"],
            productivity_score=row["productivity_score"],
            mood_elaboration=row["mood_elaboration"] or None,
            energy_elaboration=row["energy_elaboration"] or None,
            productivity_elaboration=row["productivity_elaboration"] or None,
            general_notes=row["general_notes"] or None,
            bed_time=bed_t,
            wake_time=wake_t,
            sleep_quality=row["sleep_quality"] if _valid_score(row["sleep_quality"]) else None,
            sleep_notes=row["sleep_notes"] or None,
            created_at=stamp.replace(microsecond=0),
            updated_at=now,
        )
    if by_date:
        bind.execute(entries.insert(), list(by_date.values()))

    if not has_meals:
        return skipped
    meal_rows = []
    for row in bind.execute(sa.text("SELECT * FROM legacy_meal_entries ORDER BY id")).mappings():
        when = _dt(row["time"])
        day = when.date() if when else date_of_legacy_id.get(row["daily_entry_id"])
        meal_type = (row["meal_type"] or "").strip().lower()
        if day is None or not row["description"]:
            skipped += 1
            continue
        if meal_type not in ("breakfast", "lunch", "dinner", "snack"):
            meal_type = "snack"
        meal_rows.append(
            dict(
                meal_date=day,
                meal_time=(when or datetime(2000, 1, 1, 12)).time().replace(second=0, microsecond=0),
                meal_type=meal_type,
                description=row["description"],
                satisfaction_score=(
                    row["satisfaction_score"] if _valid_score(row["satisfaction_score"]) else None
                ),
                created_at=now,
            )
        )
    if meal_rows:
        bind.execute(meals.insert(), meal_rows)
    return skipped


def downgrade() -> None:
    op.drop_table("meal_entries")
    op.drop_table("entry_revisions")
    op.drop_table("daily_entries")
