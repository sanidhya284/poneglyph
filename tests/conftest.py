"""Shared fixtures. Needs the compose Postgres running (`make up`)."""

from pathlib import Path

import pytest

from poneglyph.config import Settings, get_settings
from poneglyph.ingest.plfs_files import PlfsApiFiles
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


REPO_ROOT = Path(__file__).resolve().parents[1]
PLFS_FIXTURE_DIR = REPO_ROOT / "tests" / "fixtures" / "plfs"


@pytest.fixture
def plfs_fixture_files() -> PlfsApiFiles:
    """Committed PLFS slices (tests/fixtures/plfs). A missing file fails the test."""
    files = PlfsApiFiles.in_folder(PLFS_FIXTURE_DIR)
    missing = [str(p) for p in files.all_paths() if not p.is_file()]
    if missing:
        pytest.fail(f"PLFS fixture files missing: {missing} (run scripts/make_test_fixtures.py)")
    return files


@pytest.fixture
def plfs_raw_files() -> PlfsApiFiles:
    """The full downloaded PLFS files. For @pytest.mark.fulldata tests; missing = failure."""
    files = PlfsApiFiles.raw(REPO_ROOT)
    missing = [str(p) for p in files.all_paths() if not p.is_file()]
    if missing:
        pytest.fail(f"full PLFS files missing from data/raw: {missing} (download them first)")
    return files
