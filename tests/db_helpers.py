"""Helpers for creating the throwaway test database. Test-only code."""

import re

from sqlalchemy import create_engine, make_url, text

TEST_DB_NAME = "poneglyph_test"

# Only plain lowercase identifiers; the name is interpolated into DROP/CREATE DATABASE.
_SAFE_DB_NAME = re.compile(r"^[a-z0-9_]+$")


class UnsafeTestDatabaseError(RuntimeError):
    """Raised when asked to drop a database that is not clearly a test database."""


def check_test_db_name(name: str) -> None:
    """Refuse any database name that doesn't end in "_test" or isn't a plain identifier."""
    if not name.endswith("_test"):
        raise UnsafeTestDatabaseError(
            f"refusing to drop database {name!r}: test database names must end in '_test'"
        )
    if not _SAFE_DB_NAME.match(name):
        raise UnsafeTestDatabaseError(
            f"refusing to drop database {name!r}: only [a-z0-9_] characters are allowed"
        )


def recreate_test_database(admin_url: str, name: str) -> str:
    """Drop and recreate database `name` using admin_url; return a URL pointing at it.

    The name guard runs before any connection is made.
    """
    check_test_db_name(name)
    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as conn:
            # WITH (FORCE) disconnects leftover sessions from a previous run (Postgres 13+).
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            conn.execute(text(f'CREATE DATABASE "{name}"'))
    finally:
        admin_engine.dispose()
    return make_url(admin_url).set(database=name).render_as_string(hide_password=False)
