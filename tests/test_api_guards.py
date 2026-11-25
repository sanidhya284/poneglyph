"""Abuse guards on POST /check (P21, ADR 0034), through the real app and replayed cassettes.

Claims are the synthetic inputs already recorded for tests/test_api_check.py.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from poneglyph.api.app import create_app, max_body_bytes
from poneglyph.api.notices import INDEPENDENCE, PERSONAL_INFORMATION
from poneglyph.config import Settings
from poneglyph.db.models import LlmCall, QueryLog, ResponseCache
from poneglyph.llm import factory
from tests.llm_helpers import CF_MODEL, FakeProvider
from tests.test_api_check import BIHAR, MIZORAM, VAGUE

NOTICES = {"independence": INDEPENDENCE, "personal_information": PERSONAL_INFORMATION}


def make_settings(url: str, **changes: Any) -> Settings:
    base: dict[str, Any] = {
        "database_url": url,
        "llm_provider": "cloudflare",
        "llm_model": CF_MODEL,
        "llm_mode": "replay",
        "poneglyph_env": "dev",
        "rate_limit_burst": 100,
    }
    base.update(changes)
    return Settings(**base)


class DayClock:
    def __init__(self) -> None:
        self.now = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


def make_client(
    url: str, ip: str = "203.0.113.7", clock: DayClock | None = None, **changes: Any
) -> TestClient:
    app = create_app(make_settings(url, **changes), utc_now=clock or DayClock())
    return TestClient(app, client=(ip, 50000))


def post(c: TestClient, text: str) -> Any:
    return c.post("/check", json={"claim": text})


def query_log_rows(engine: Engine) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(QueryLog)) or 0


# --- notices ---------------------------------------------------------------------------


def test_notices_on_fresh_and_cached_answers_but_not_in_the_cache(
    eval_engine: Engine, migrated_db_url: str
) -> None:
    c = make_client(migrated_db_url)
    fresh = post(c, BIHAR)
    cached = post(c, BIHAR)
    assert fresh.status_code == cached.status_code == 200
    assert fresh.json()["notices"] == NOTICES and fresh.json()["cached"] is False
    assert cached.json()["notices"] == NOTICES and cached.json()["cached"] is True
    with Session(eval_engine) as session:
        [stored] = session.scalars(select(ResponseCache)).all()
        assert "notices" not in stored.response


def test_personal_information_notice_points_at_cloudflare_terms() -> None:
    assert "Cloudflare Workers AI" in PERSONAL_INFORMATION
    assert "developers.cloudflare.com/workers-ai/platform/data-usage/" in PERSONAL_INFORMATION
    assert "SHA-256" in PERSONAL_INFORMATION


# --- burst limit (middleware) ----------------------------------------------------------


def test_burst_limit_gives_429_with_retry_after(eval_engine: Engine, migrated_db_url: str) -> None:
    c = make_client(migrated_db_url, rate_limit_burst=2, rate_limit_per_minute=6)
    assert post(c, BIHAR).status_code == 200
    assert post(c, BIHAR).status_code == 200
    refused = post(c, BIHAR)
    assert refused.status_code == 429
    assert refused.json() == {"error": "rate_limited", "notices": NOTICES}
    assert refused.headers["Retry-After"] == "10"
    # Another client has its own bucket.
    other = TestClient(c.app, client=("198.51.100.9", 50000))
    assert post(other, BIHAR).status_code == 200


def test_rate_limited_invalid_json_gets_429_not_422(
    eval_engine: Engine, migrated_db_url: str
) -> None:
    c = make_client(migrated_db_url, rate_limit_burst=1)
    bad = {"content": b"{not json", "headers": {"content-type": "application/json"}}
    assert c.post("/check", **bad).status_code == 422  # first request: parsed, invalid
    refused = c.post("/check", **bad)  # second: refused before the body is parsed
    assert refused.status_code == 429 and refused.json()["error"] == "rate_limited"
    assert query_log_rows(eval_engine) == 0


def test_health_is_never_limited(migrated_db_url: str) -> None:
    c = make_client(migrated_db_url, rate_limit_burst=1)
    assert all(c.get("/health").status_code == 200 for _ in range(5))


def test_ipv6_clients_in_one_64_share_a_bucket(eval_engine: Engine, migrated_db_url: str) -> None:
    app = create_app(make_settings(migrated_db_url, rate_limit_burst=1))
    first = TestClient(app, client=("2001:db8:1:2::1", 50000))
    same_64 = TestClient(app, client=("2001:db8:1:2::99", 50000))
    other_64 = TestClient(app, client=("2001:db8:1:3::1", 50000))
    assert post(first, BIHAR).status_code == 200
    assert post(same_64, BIHAR).status_code == 429
    assert post(other_64, BIHAR).status_code == 200


def test_forwarded_ipv6_client_behind_a_trusted_proxy(
    eval_engine: Engine, migrated_db_url: str
) -> None:
    app = create_app(make_settings(migrated_db_url, rate_limit_burst=1, trusted_proxies="10.0.0.2"))
    caddy = TestClient(app, client=("10.0.0.2", 50000))

    def via_caddy(client_ip: str) -> int:
        return caddy.post(
            "/check", json={"claim": BIHAR}, headers={"X-Forwarded-For": client_ip}
        ).status_code

    assert via_caddy("2001:db8:1:2::1") == 200
    assert via_caddy("2001:db8:1:2::2") == 429  # same /64
    assert via_caddy("2001:db8:9:9::1") == 200  # another /64: Caddy's own address isn't the key


# --- body size and claim length --------------------------------------------------------


def test_oversized_content_length_gets_413_before_parsing(
    eval_engine: Engine, migrated_db_url: str
) -> None:
    c = make_client(migrated_db_url, max_claim_chars=50)
    body = b"x" * (max_body_bytes(50) + 1)  # not even JSON: never parsed
    response = c.post("/check", content=body, headers={"content-type": "application/json"})
    assert response.status_code == 413
    assert response.json() == {"error": "request_too_large", "notices": NOTICES}
    assert query_log_rows(eval_engine) == 0


def test_max_claim_chars_comes_from_settings(eval_engine: Engine, migrated_db_url: str) -> None:
    c = make_client(migrated_db_url, max_claim_chars=len(BIHAR))
    too_long = post(c, BIHAR + "x")
    assert too_long.status_code == 422
    assert too_long.json() == {
        "error": "claim_too_long",
        "max_chars": len(BIHAR),
        "notices": NOTICES,
    }
    assert query_log_rows(eval_engine) == 0  # no pipeline call, nothing logged
    assert post(c, BIHAR).status_code == 200  # exactly at the limit


# --- per-client daily cap --------------------------------------------------------------


def test_daily_cap_counts_only_requests_that_reach_the_llm(
    eval_engine: Engine, migrated_db_url: str
) -> None:
    clock = DayClock()
    c = make_client(migrated_db_url, clock=clock, rate_limit_per_day=2, max_claim_chars=100)
    # Rejected before the model: these don't count.
    assert post(c, "x" * 101).status_code == 422
    assert c.post("/check", content=b"y" * 2000).status_code == 413
    assert post(c, BIHAR).status_code == 200
    assert post(c, MIZORAM).status_code == 200
    refused = post(c, VAGUE)
    assert refused.status_code == 429
    assert refused.json() == {"error": "daily_ip_limit", "notices": NOTICES}
    assert refused.headers["Retry-After"] == str(12 * 3600)  # until 00:00 UTC
    # A cache hit is still answered and doesn't count.
    cached = post(c, BIHAR)
    assert cached.status_code == 200 and cached.json()["cached"] is True
    # The refusal wrote nothing: two answered claims plus one cache hit.
    assert query_log_rows(eval_engine) == 3
    # Another client is unaffected.
    assert post(TestClient(c.app, client=("198.51.100.9", 50000)), VAGUE).status_code == 200
    # The next UTC day starts afresh.
    clock.now += timedelta(hours=12)
    assert post(c, VAGUE).status_code == 200


# --- the daily neuron limit, end to end ------------------------------------------------


def test_daily_neuron_limit_end_to_end(
    eval_engine: Engine, migrated_db_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Cache BIHAR first, from replay, under the same provider and model.
    assert post(make_client(migrated_db_url), BIHAR).status_code == 200

    fake = FakeProvider("cloudflare", CF_MODEL)
    monkeypatch.setattr(factory, "build_provider", lambda _settings: fake)
    with Session(eval_engine) as session, session.begin():
        session.add(
            LlmCall(
                created_at=datetime.now(UTC),
                provider="cloudflare",
                model=CF_MODEL,
                purpose="check",
                cassette_key=None,
                tokens_in=1,
                tokens_out=1,
                cost_usd=Decimal(0),
                latency_ms=1,
                neurons=Decimal(2000),  # the whole dev cap
            )
        )
    live = make_client(migrated_db_url, llm_mode="live", cf_daily_neuron_cap_dev=2000)
    before = query_log_rows(eval_engine)

    refused = post(live, MIZORAM)
    assert refused.status_code == 503
    assert refused.json() == {"error": "daily_limit_reached", "notices": NOTICES}
    assert fake.calls == 0  # refused before the provider
    with Session(eval_engine) as session:
        rows = session.scalars(select(QueryLog).order_by(QueryLog.id)).all()
        assert len(rows) == before + 1
        assert rows[-1].reason_code == "daily_limit_reached" and rows[-1].verdict is None

    # A claim already answered is still served from the cache at the limit.
    cached = post(live, BIHAR)
    assert cached.status_code == 200 and cached.json()["cached"] is True
    assert fake.calls == 0
