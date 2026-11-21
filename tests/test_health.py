"""Tests for GET /health, against the real compose Postgres and an unreachable one."""

import logging

import pytest
from fastapi.testclient import TestClient

import poneglyph
from poneglyph.api.app import create_app
from poneglyph.config import Settings

# Port 1 on localhost refuses connections immediately; the password is a marker
# we check never leaks into the response or the logs.
UNREACHABLE_DB_URL = "postgresql+psycopg://leaky_user:leaky_secret@127.0.0.1:1/nope"


def test_health_ok_with_real_database(test_settings: Settings) -> None:
    with TestClient(create_app(test_settings)) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "ok", "version": poneglyph.__version__}


def test_health_503_when_database_unreachable(caplog: pytest.LogCaptureFixture) -> None:
    settings = Settings(database_url=UNREACHABLE_DB_URL)

    with caplog.at_level(logging.WARNING), TestClient(create_app(settings)) as client:
        response = client.get("/health")

    assert response.status_code == 503
    assert response.json() == {
        "status": "error",
        "db": "unavailable",
        "version": poneglyph.__version__,
    }
    # No credentials or exception details in the response or the logs.
    assert "leaky" not in response.text
    assert "Traceback" not in response.text
    assert "leaky" not in caplog.text
    assert "127.0.0.1:1" in caplog.text
