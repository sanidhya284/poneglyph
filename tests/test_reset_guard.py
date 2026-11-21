"""Tests for the `make reset-db` guard: PONEGLYPH_ENV must be "dev" AND the host local."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from poneglyph.db import reset_guard
from poneglyph.db.reset_guard import is_local_database_url, reset_refusal_reason

LOCAL_URL = "postgresql+psycopg://u:hunter2@localhost:5433/poneglyph"
REMOTE_URL = "postgresql+psycopg://u:hunter2@db.example.com:5432/poneglyph"


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://u:p@localhost:5433/poneglyph",
        "postgresql+psycopg://u:p@127.0.0.1:5433/poneglyph",
        "postgresql+psycopg://u:p@[::1]:5433/poneglyph",
        "postgresql+psycopg://u:p@LOCALHOST/poneglyph",
    ],
)
def test_local_urls_are_local(url: str) -> None:
    assert is_local_database_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://u:p@db:5432/poneglyph",  # compose service name
        "postgresql+psycopg://u:p@db.example.com:5432/poneglyph",
        "postgresql+psycopg://u:p@10.0.0.5:5432/poneglyph",
        "postgresql+psycopg://u:p@localhost.example.com/poneglyph",
        "postgresql+psycopg:///poneglyph",  # no host
        "not a url",
    ],
)
def test_non_local_urls_are_not_local(url: str) -> None:
    assert not is_local_database_url(url)


@pytest.mark.parametrize(
    ("database_url", "poneglyph_env", "expected_in_reason"),
    [
        (LOCAL_URL, None, "PONEGLYPH_ENV is unset"),
        (LOCAL_URL, "prod", "PONEGLYPH_ENV is 'prod'"),
        (LOCAL_URL, "", "PONEGLYPH_ENV is ''"),
        (LOCAL_URL, "Dev", "PONEGLYPH_ENV is 'Dev'"),  # exact match only
        (REMOTE_URL, "dev", "DATABASE_URL host is 'db.example.com'"),
    ],
)
def test_refusal_reasons(
    database_url: str, poneglyph_env: str | None, expected_in_reason: str
) -> None:
    reason = reset_refusal_reason(database_url, poneglyph_env)

    assert reason is not None
    assert expected_in_reason in reason
    assert "hunter2" not in reason


def test_dev_and_local_is_allowed() -> None:
    assert reset_refusal_reason(LOCAL_URL, "dev") is None


@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Run main() from an empty folder (no .env file) with a fresh settings cache."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PONEGLYPH_ENV", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    reset_guard.get_settings.cache_clear()
    yield
    reset_guard.get_settings.cache_clear()


@pytest.mark.parametrize(
    ("database_url", "poneglyph_env"),
    [
        (LOCAL_URL, None),  # unset
        (LOCAL_URL, "prod"),
        (REMOTE_URL, "dev"),
    ],
)
def test_main_refuses(
    isolated_env: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    database_url: str,
    poneglyph_env: str | None,
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    if poneglyph_env is not None:
        monkeypatch.setenv("PONEGLYPH_ENV", poneglyph_env)

    exit_code = reset_guard.main()

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "reset-db refused" in captured.err
    assert "hunter2" not in captured.err + captured.out


def test_main_allows_dev_with_local_host(
    isolated_env: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATABASE_URL", LOCAL_URL)
    monkeypatch.setenv("PONEGLYPH_ENV", "dev")

    exit_code = reset_guard.main()

    assert exit_code == 0
    assert capsys.readouterr().err == ""
