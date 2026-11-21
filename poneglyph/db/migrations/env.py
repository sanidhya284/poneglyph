"""Alembic environment: runs migrations against Settings.database_url (online mode only)."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

from poneglyph.config import get_settings
from poneglyph.db.models import Base

config = context.config

if config.config_file_name is not None:
    # Keep already-configured loggers (e.g. the app's) working when run in-process.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def database_url() -> str:
    """URL passed in by the caller (tests), else DATABASE_URL from Settings. Never hardcoded."""
    passed = config.attributes.get("database_url")
    if isinstance(passed, str):
        return passed
    return get_settings().database_url


def run_migrations_online() -> None:
    """Connect and run migrations in a transaction."""
    engine = create_engine(database_url())
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=target_metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    raise RuntimeError("Offline (--sql) migrations are not supported; run against a database.")

run_migrations_online()
