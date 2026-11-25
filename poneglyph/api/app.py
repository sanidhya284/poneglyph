"""FastAPI app factory, GET /health and POST /check (P17)."""

import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine, make_url, text
from sqlalchemy.exc import ArgumentError, SQLAlchemyError
from sqlalchemy.orm import Session

import poneglyph
from poneglyph.config import Settings, get_settings
from poneglyph.db.session import make_engine
from poneglyph.explain.writer import ExplanationWriter
from poneglyph.extract.llm_extractor import build_llm_extractor
from poneglyph.llm.budget import BudgetExceeded
from poneglyph.llm.factory import build_llm
from poneglyph.llm.provider import LLMError
from poneglyph.llm.record_replay import CassetteMissingError
from poneglyph.pipeline import CheckResponse, Pipeline, claim_hash, log_query, run_check

logger = logging.getLogger(__name__)


class CheckRequest(BaseModel):
    """Body of POST /check. The text is untrusted (rule 8): it only goes to extraction."""

    model_config = ConfigDict(extra="forbid")

    claim: str = Field(min_length=1, max_length=Settings.model_fields["max_claim_chars"].default)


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


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the FastAPI app. Pass settings in tests; otherwise read from the environment."""
    app_settings = settings if settings is not None else get_settings()
    engine = make_engine(app_settings)
    db_target = redacted_db_target(app_settings.database_url)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        engine.dispose()

    app = FastAPI(title="Poneglyph", version=poneglyph.__version__, lifespan=lifespan)
    app.state.engine = engine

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

    @app.post("/check", response_model=CheckResponse)
    def check(body: CheckRequest) -> CheckResponse | JSONResponse:
        """Check one claim (ADR 0030). The claim text is never stored or logged (rule 9)."""
        started = time.monotonic()
        try:
            with Session(engine) as session, session.begin():
                return run_check(session, body.claim, pipeline())
        except BudgetExceeded:
            error = "daily_limit_reached"
        except (LLMError, CassetteMissingError):
            error = "llm_unavailable"
        logger.warning("check: %s", error)
        with Session(engine) as session, session.begin():
            log_query(session, claim_hash(body.claim), None, error, started)
        return JSONResponse(status_code=503, content={"error": error})

    return app
