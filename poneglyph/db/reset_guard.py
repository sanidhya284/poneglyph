"""Guard for `make reset-db` (dev only). Both checks must pass, or it refuses:

1. PONEGLYPH_ENV is explicitly "dev" (unset or any other value refuses), and
2. DATABASE_URL's host is this machine (localhost, 127.0.0.1 or ::1).

The host check alone isn't enough: on a single-box server, compose runs Postgres
locally too, so production's DATABASE_URL can also say localhost.

Run as `python -m poneglyph.db.reset_guard`; exit code 0 means "OK to reset".
Messages show only the host, never the full URL (it contains the password).
"""

import sys

from sqlalchemy import make_url
from sqlalchemy.exc import ArgumentError

from poneglyph.config import get_settings

LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
REQUIRED_ENV = "dev"


def database_host(database_url: str) -> str | None:
    """Host part of a database URL, or None if there is none or the URL is unparseable."""
    try:
        return make_url(database_url).host
    except ArgumentError:
        return None


def is_local_database_url(database_url: str) -> bool:
    """True only if the URL's host is explicitly localhost / 127.0.0.1 / ::1."""
    host = database_host(database_url)
    return host is not None and host.lower() in LOCAL_HOSTS


def reset_refusal_reason(database_url: str, poneglyph_env: str | None) -> str | None:
    """Why reset-db must not run, or None if both checks pass."""
    if poneglyph_env != REQUIRED_ENV:
        stated = "unset" if poneglyph_env is None else repr(poneglyph_env)
        return f"PONEGLYPH_ENV is {stated}; it must be exactly {REQUIRED_ENV!r}."
    if not is_local_database_url(database_url):
        host = database_host(database_url)
        return (
            f"DATABASE_URL host is {host!r}, not one of {sorted(LOCAL_HOSTS)}."
            if host is not None
            else "DATABASE_URL has no host or can't be parsed."
        )
    return None


def main() -> int:
    """Exit 0 if reset is allowed, else print why and exit 1."""
    settings = get_settings()
    reason = reset_refusal_reason(settings.database_url, settings.poneglyph_env)
    if reason is None:
        return 0
    print(f"reset-db refused: {reason}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
