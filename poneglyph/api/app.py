"""FastAPI app factory, GET /health and POST /check (P17), with abuse guards (P21, ADR 0034),
and the public page at / (poneglyph/web, ADR 0040).

POST /check, in order:
  1. CheckGuards middleware (before the body is parsed): per-client burst limit (429
     rate_limited), then Content-Length (413 request_too_large).
  2. Body validation; a claim longer than MAX_CLAIM_CHARS gets 422 claim_too_long.
  3. run_check: a cache hit is answered at once; on a miss, the per-client daily cap (429
     daily_ip_limit) is counted just before the model is called.
  4. The neuron/dollar budget guard: 503 daily_limit_reached.
Every /check response, success or error, carries the independence and personal-information
notices (poneglyph/api/notices.py), added here and never cached.
"""

import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Literal

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine, make_url, text
from sqlalchemy.exc import ArgumentError, SQLAlchemyError
from sqlalchemy.orm import Session

import poneglyph
from poneglyph.api.client_ip import parse_networks
from poneglyph.api.guards import CheckGuards
from poneglyph.api.notices import NOTICES, Notices, error_response
from poneglyph.api.rate_limit import DailyCounter, TokenBucketLimiter
from poneglyph.config import Settings, get_settings
from poneglyph.db.session import make_engine
from poneglyph.explain.writer import ExplanationWriter
from poneglyph.extract.llm_extractor import build_llm_extractor
from poneglyph.llm.budget import BudgetExceeded
from poneglyph.llm.factory import build_llm
from poneglyph.llm.provider import LLMError
from poneglyph.llm.record_replay import CassetteMissingError
from poneglyph.pipeline import CheckResponse, Pipeline, claim_hash, log_query, run_check
from poneglyph.web.routes import SECURITY_HEADERS, add_web

logger = logging.getLogger(__name__)


class CheckRequest(BaseModel):
    """Body of POST /check. The text is untrusted (rule 8): it only goes to extraction."""

    model_config = ConfigDict(extra="forbid")

    # The length cap is MAX_CLAIM_CHARS, checked in the handler (it's a runtime setting).
    claim: str = Field(min_length=1)


class CheckApiResponse(CheckResponse):
    """The /check body: the pipeline's response plus the notices (never cached)."""

    notices: Notices


class DailyIpLimitReached(Exception):
    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__("per-client daily limit reached")
        self.retry_after_seconds = retry_after_seconds


class HealthResponse(BaseModel):
    """Body of GET /health."""

    status: Literal["ok", "error"]
    db: Literal["ok", "unavailable"]
    version: str


def redacted_db_target(database_url: str) -> str:
    """Return "host:port" from a database URL, dropping user, password and db name.

    Used for logs only, so credentials in DATABASE_URL never reach a log line.
    """
    try:
        url = make_url(database_url)
    except ArgumentError:
        return "<unparseable url>"
    host = url.host or "<no host>"
    port = url.port if url.port is not None else "<default port>"
    return f"{host}:{port}"


def max_body_bytes(max_claim_chars: int) -> int:
    """The largest /check body accepted: up to 4 UTF-8 bytes per character, plus JSON room."""
    return 4 * max_claim_chars + 1024


def create_app(
    settings: Settings | None = None,
    monotonic: Callable[[], float] = time.monotonic,
    utc_now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> FastAPI:
    """Build the FastAPI app. Pass settings (and clocks) in tests; otherwise read from the
    environment."""
    app_settings = settings if settings is not None else get_settings()
    engine = make_engine(app_settings)
    db_target = redacted_db_target(app_settings.database_url)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        engine.dispose()

    app = FastAPI(title="Poneglyph", version=poneglyph.__version__, lifespan=lifespan)
    app.state.engine = engine
    app.add_middleware(
        CheckGuards,
        limiter=TokenBucketLimiter(
            app_settings.rate_limit_burst,
            app_settings.rate_limit_per_minute,
            app_settings.rate_limit_max_clients,
            monotonic,
        ),
        trusted_proxies=parse_networks(app_settings.trusted_proxies.split(",")),
        max_body_bytes=max_body_bytes(app_settings.max_claim_chars),
    )

    @app.middleware("http")
    async def security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    add_web(app, app_settings)
    daily = DailyCounter(
        app_settings.rate_limit_per_day, app_settings.rate_limit_max_clients, utc_now
    )

    @app.get("/health", response_model=HealthResponse)
    def health(request: Request) -> JSONResponse:
        """Report whether the API is up and the database answers SELECT 1."""
        request_engine: Engine = request.app.state.engine
        try:
            with request_engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except SQLAlchemyError as exc:
            # Exception text can include the connection string, so log only the
            # exception class and the redacted host:port.
            logger.warning("health: database unavailable (%s) at %s", type(exc).__name__, db_target)
            body = HealthResponse(status="error", db="unavailable", version=poneglyph.__version__)
            return JSONResponse(status_code=503, content=body.model_dump())
        body = HealthResponse(status="ok", db="ok", version=poneglyph.__version__)
        return JSONResponse(status_code=200, content=body.model_dump())

    def pipeline() -> Pipeline:
        """Built on the first /check call, so /health works without LLM settings."""
        built: Pipeline | None = getattr(app.state, "pipeline", None)
        if built is None:
            extractor = build_llm_extractor(app_settings, purpose="check")
            explain_llm = build_llm(app_settings, purpose="check_explain")
            built = Pipeline(
                extractor=extractor,
                writer=ExplanationWriter(explain_llm, app_settings.explain_max_tokens),
                settings=app_settings,
                provider=app_settings.llm_provider,
                model=app_settings.llm_model,
            )
            app.state.pipeline = built
        return built

    @app.post("/check", response_model=CheckApiResponse)
    def check(body: CheckRequest, request: Request) -> CheckApiResponse | JSONResponse:
        """Check one claim (ADR 0030). The claim text is never stored or logged (rule 9)."""
        if len(body.claim) > app_settings.max_claim_chars:
            return error_response(422, "claim_too_long", max_chars=app_settings.max_claim_chars)
        # Set by CheckGuards; the fallback only matters if the middleware were removed.
        client_key: str = getattr(request.state, "client_key", "unknown")

        def before_llm() -> None:
            decision = daily.take(client_key)
            if not decision.allowed:
                raise DailyIpLimitReached(decision.retry_after_seconds)

        started = time.monotonic()
        try:
            with Session(engine) as session, session.begin():
                response = run_check(session, body.claim, pipeline(), before_llm=before_llm)
            return CheckApiResponse(**response.model_dump(), notices=NOTICES)
        except DailyIpLimitReached as refused:
            # Refused before any model call; nothing is written (like the burst limit).
            return error_response(429, "daily_ip_limit", refused.retry_after_seconds)
        except BudgetExceeded:
            error = "daily_limit_reached"
        except (LLMError, CassetteMissingError):
            error = "llm_unavailable"
        logger.warning("check: %s", error)
        with Session(engine) as session, session.begin():
            log_query(session, claim_hash(body.claim), None, error, started)
        return error_response(503, error)

    return app
