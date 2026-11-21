"""FastAPI app factory and the /health endpoint."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import Engine, make_url, text
from sqlalchemy.exc import ArgumentError, SQLAlchemyError

import poneglyph
from poneglyph.config import Settings, get_settings
from poneglyph.db.session import make_engine

logger = logging.getLogger(__name__)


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

    return app
