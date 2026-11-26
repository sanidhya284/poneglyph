"""Tests for the guard that stops the test fixture dropping a real database."""

import pytest

from tests.db_helpers import UnsafeTestDatabaseError, check_test_db_name, recreate_test_database


@pytest.mark.parametrize("name", ["poneglyph", "postgres", "poneglyph_testing", "test"])
def test_guard_rejects_names_not_ending_in_test(name: str) -> None:
    with pytest.raises(UnsafeTestDatabaseError, match="must end in '_test'"):
        check_test_db_name(name)


def test_guard_rejects_unsafe_characters() -> None:
    with pytest.raises(UnsafeTestDatabaseError, match="only"):
        check_test_db_name('x"; DROP DATABASE poneglyph; --_test')


def test_guard_accepts_test_name() -> None:
    check_test_db_name("poneglyph_test")  # does not raise


def test_recreate_refuses_before_connecting() -> None:
    # The URL is unreachable: if the guard didn't run first, we'd get a connection
    # error instead of UnsafeTestDatabaseError.
    with pytest.raises(UnsafeTestDatabaseError):
        recreate_test_database("postgresql+psycopg://x:x@127.0.0.1:1/x", "poneglyph")


def test_each_checkout_gets_its_own_test_database() -> None:
    """Parallel sessions in different checkouts/worktrees must not drop each other's database."""
    from pathlib import Path

    from tests.db_helpers import TEST_DB_NAME, test_db_name

    a = test_db_name(Path("/work/poneglyph"))
    b = test_db_name(Path("/work/poneglyph-worksheet"))
    assert a != b
    assert a == test_db_name(Path("/work/poneglyph"))  # stable for one checkout
    for name in (a, b, TEST_DB_NAME):
        check_test_db_name(name)  # ends in _test, safe characters
        assert name.startswith("poneglyph_") and len(name) <= 63  # Postgres identifier limit
    assert test_db_name(Path(__file__).resolve().parents[1]) == TEST_DB_NAME
