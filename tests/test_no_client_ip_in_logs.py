"""Client addresses never reach a log (P21, ADR 0034; ADR 0009: no personal data).

- The app's own log lines, across every /check outcome, never contain the client address.
- uvicorn's access log (which prints "IP:port - request line") is switched off wherever the API
  is started: the Dockerfile and the dev compose file. The running container is also checked by
  hand after a request (see the P21 devlog entry).
"""

import logging
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from poneglyph.api.app import create_app
from poneglyph.config import Settings
from tests.conftest import REPO_ROOT
from tests.llm_helpers import CF_MODEL
from tests.test_api_check import BIHAR

CLIENT_IP = "203.0.113.77"
CLIENT_IPV6 = "2001:db8:77:77::77"


def test_app_logs_never_contain_the_client_address(
    eval_engine: Engine, migrated_db_url: str, caplog: pytest.LogCaptureFixture
) -> None:
    settings = Settings(
        database_url=migrated_db_url,
        llm_provider="cloudflare",
        llm_model=CF_MODEL,
        llm_mode="replay",
        rate_limit_burst=2,
        rate_limit_per_day=1,
    )
    caplog.set_level(logging.DEBUG)
    app = create_app(settings)
    for address in (CLIENT_IP, CLIENT_IPV6):
        c = TestClient(app, client=(address, 50000))
        no_cassette = c.post("/check", json={"claim": "Synthetic: no cassette for this one."})
        assert no_cassette.status_code == 503  # logged as "check: llm_unavailable"
        assert c.post("/check", json={"claim": BIHAR}).status_code == 429  # daily_ip_limit
        assert c.post("/check", json={"claim": BIHAR}).status_code == 429  # rate_limited
    text = "\n".join(record.getMessage() for record in caplog.records)
    assert "check: llm_unavailable" in text  # the capture works
    assert CLIENT_IP not in text
    assert "2001:db8:77:77" not in text


def test_uvicorn_access_log_is_off_in_the_dockerfile_and_compose() -> None:
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    cmds = [line for line in dockerfile.splitlines() if line.startswith("CMD ")]
    assert len(cmds) == 2  # the dev and prod stages (ADR 0036)
    for cmd in cmds:
        assert "uvicorn" in cmd and "--no-access-log" in cmd, cmd

    compose = yaml.safe_load(Path(REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    command = compose["services"]["api"]["command"]
    assert command[0] == "uvicorn" and "--no-access-log" in command
