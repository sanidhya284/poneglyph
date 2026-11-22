"""Shared fixtures. Needs the compose Postgres running (`make up`)."""

import pytest

from poneglyph.config import Settings, get_settings
from tests.db_helpers import TEST_DB_NAME, recreate_test_database, run_alembic


@pytest.fixture
def fresh_test_db_url() -> str:
    """URL of an empty poneglyph_test database, dropped and recreated for each test.

    Per-test (not per-session) so every migration test really starts from empty.
    """
    # DATABASE_URL from .env is used only as the admin connection to create the test DB.
    admin_url = get_settings().database_url
    return recreate_test_database(admin_url, TEST_DB_NAME)


@pytest.fixture
def test_settings(fresh_test_db_url: str) -> Settings:
    """Settings pointing at a freshly recreated, empty poneglyph_test database."""
    return Settings(database_url=fresh_test_db_url)


@pytest.fixture
def migrated_db_url(fresh_test_db_url: str) -> str:
    """URL of a freshly recreated poneglyph_test database migrated to head."""
    run_alembic(fresh_test_db_url, "upgrade", "head")
    return fresh_test_db_url
