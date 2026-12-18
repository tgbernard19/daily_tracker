"""Bring the database schema up to date with Alembic."""
from alembic import command
from alembic.config import Config

from .config import PROJECT_ROOT, database_url


def alembic_config(url: str | None = None) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", (url or database_url()).replace("%", "%%"))
    return cfg


def upgrade_database(url: str | None = None) -> None:
    """Create or upgrade the database. Safe to call on every start."""
    command.upgrade(alembic_config(url), "head")


if __name__ == "__main__":
    upgrade_database()
    print(f"Database is up to date: {database_url()}")
