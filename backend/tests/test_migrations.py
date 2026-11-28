"""Runs real migrations against the PostgreSQL test database (needs TEST_DATABASE_URL)."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _alembic_config(database_url: str) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.attributes["database_url"] = database_url
    config.attributes["configure_logger"] = False
    return config


def test_migrations_upgrade_and_downgrade_cleanly(test_database_url):
    config = _alembic_config(test_database_url)
    engine = create_engine(test_database_url)
    try:
        command.downgrade(config, "base")
        command.upgrade(config, "head")
        tables = inspect(engine).get_table_names()
        assert "clinics" in tables
        assert "alembic_version" in tables

        command.downgrade(config, "base")
        assert "clinics" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(config, "head")
        engine.dispose()
