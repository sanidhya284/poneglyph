"""Helpers for creating the throwaway test database. Test-only code."""

import hashlib
import re
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, make_url, text


def test_db_name(repo_root: Path) -> str:
    """The throwaway test database for one checkout: poneglyph_<8 hex of its path>_test.

    Each checkout or git worktree gets its own name, so test runs in parallel sessions (one
    per worktree) don't drop each other's database mid-run. It still ends in "_test", so the
    guard below accepts it.
    """
    digest = hashlib.sha256(str(repo_root.resolve()).encode("utf-8")).hexdigest()[:8]
    return f"poneglyph_{digest}_test"


TEST_DB_NAME = test_db_name(Path(__file__).resolve().parents[1])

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


ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"


def run_alembic(database_url: str, action: str, target: str) -> None:
    """Run `alembic upgrade|downgrade <target>` against database_url, in-process."""
    config = Config(str(ALEMBIC_INI))
    config.attributes["database_url"] = database_url
    if action == "upgrade":
        command.upgrade(config, target)
    elif action == "downgrade":
        command.downgrade(config, target)
    else:
        raise ValueError(f"unknown alembic action: {action}")
