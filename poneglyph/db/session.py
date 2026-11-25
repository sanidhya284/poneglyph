"""SQLAlchemy engine and session factory, built from Settings on demand (never at import time)."""

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from poneglyph.config import Settings

# Seconds to wait for a TCP connection to Postgres before giving up.
# Keeps /health from hanging when the database host is unreachable.
CONNECT_TIMEOUT_SECONDS = 3

# Connections per engine: 5 kept open, up to 2 more under load. The api holds three engines
# (the app's, and one per budget guard: extraction and explanation), so at most 21 connections,
# under production Postgres's max_connections=30 with room for migrate/ingest/psql (ADR 0036).
POOL_SIZE = 5
MAX_OVERFLOW = 2


def make_engine(settings: Settings) -> Engine:
    """Create an Engine for settings.database_url. Does not connect until first use."""
    return create_engine(
        settings.database_url,
        # Check a pooled connection is alive before handing it out, so a DB restart
        # doesn't surface as an error on the next request.
        pool_pre_ping=True,
        pool_size=POOL_SIZE,
        max_overflow=MAX_OVERFLOW,
        connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
    )


def make_sessionmaker(engine: Engine) -> sessionmaker[Session]:
    """Create a typed Session factory bound to engine."""
    return sessionmaker(bind=engine, expire_on_commit=False)
