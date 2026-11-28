"""Alembic environment. The database URL comes from app settings, never from alembic.ini."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from app import models  # noqa: F401  (registers every model on Base.metadata)
from app.core.config import get_settings
from app.db.base import Base

config = context.config

if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _database_url() -> str:
    """Tests pass an explicit URL; otherwise MIGRATION_DATABASE_URL (schema owner), then
    DATABASE_URL. The process environment is read first so the one-shot "migrate" container
    needs only the owner URL: it does not get the server's secrets, so the full server
    settings (which refuse insecure production settings) are loaded only as a fallback, e.g.
    for URLs that come from the .env file in development."""
    import os

    explicit = (
        config.attributes.get("database_url")
        or os.environ.get("MIGRATION_DATABASE_URL", "").strip()
        or os.environ.get("DATABASE_URL", "").strip()
    )
    if explicit:
        return explicit
    settings = get_settings()
    return settings.migration_database_url or settings.database_url


def run_migrations_offline() -> None:
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = create_engine(
        _database_url(), poolclass=pool.NullPool, connect_args={"connect_timeout": 5}
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
