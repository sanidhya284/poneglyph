"""`make doctor`: check the local setup before tests, ingestion or migrations run.

Checks, in order, stopping at the first failure (so one problem gives one message, not a wall
of connection errors). Each failure prints exactly one `fix:` line.
  1. Docker is running.
  2. The `db` compose container is healthy.
  3. .env exists and sets PONEGLYPH_ENV.
  4. The dev database is at the Alembic head (skipped with --skip-migration-check, which
     `make migrate` uses because its job is to get there).

With --ci (GitHub Actions, ADR 0033) there is no Docker Desktop, compose container or .env
file: the database is the workflow's postgres service. Checks 1-3 become:
  1. PONEGLYPH_ENV is set in the environment.
  2. DATABASE_URL answers `SELECT 1`.
and check 4 runs as usual.

Usage: python -m poneglyph.doctor [--skip-migration-check] [--ci]
"""

import argparse
import json
import os
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

ENV_FILE = Path(".env")
ALEMBIC_INI = Path("alembic.ini")


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str


@dataclass(frozen=True)
class CheckResult:
    ok: bool
    message: str
    fix: str = ""


Runner = Callable[[list[str]], CommandResult]


def run_command(args: list[str]) -> CommandResult:
    """Run a command, capturing output. A missing program counts as a failure."""
    try:
        done = subprocess.run(args, capture_output=True, text=True, timeout=30, check=False)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return CommandResult(returncode=127, stdout="")
    return CommandResult(done.returncode, done.stdout)


def check_docker(run: Runner) -> CheckResult:
    if run(["docker", "info"]).returncode == 0:
        return CheckResult(True, "Docker is running")
    return CheckResult(
        False,
        "Docker is not running",
        "Start Docker Desktop (open -a Docker), wait for it, then rerun.",
    )


def db_health(stdout: str) -> str | None:
    """Health of the `db` service from `docker compose ps --format json` (array or lines)."""
    text = stdout.strip()
    if not text:
        return None
    items = json.loads(text) if text.startswith("[") else [json.loads(x) for x in text.splitlines()]
    for item in items:
        if item.get("Service") == "db":
            return str(item.get("Health") or item.get("State") or "")
    return None


def check_db(run: Runner) -> CheckResult:
    result = run(["docker", "compose", "ps", "--format", "json", "db"])
    health = db_health(result.stdout) if result.returncode == 0 else None
    if health == "healthy":
        return CheckResult(True, "db container is healthy")
    return CheckResult(
        False,
        f"db container is not healthy (status: {health or 'not running'})",
        "Run `make up` (starts db + api and waits until healthy).",
    )


def check_env(read_env: Callable[[], str | None]) -> CheckResult:
    text = read_env()
    if text is None:
        return CheckResult(False, ".env is missing", "Run `cp .env.example .env`.")
    if re.search(r"^PONEGLYPH_ENV=\S+", text, re.MULTILINE):
        return CheckResult(True, ".env sets PONEGLYPH_ENV")
    return CheckResult(
        False,
        ".env does not set PONEGLYPH_ENV",
        "Add `PONEGLYPH_ENV=dev` to .env (see .env.example).",
    )


def check_env_var(environ: dict[str, str]) -> CheckResult:
    """CI mode: PONEGLYPH_ENV comes from the workflow's env, not a .env file."""
    if environ.get("PONEGLYPH_ENV", "").strip():
        return CheckResult(True, "PONEGLYPH_ENV is set in the environment")
    return CheckResult(
        False,
        "PONEGLYPH_ENV is not set in the environment",
        "Set PONEGLYPH_ENV in the workflow's env (.github/workflows/ci.yml).",
    )


def check_db_reachable(ping: Callable[[], None]) -> CheckResult:
    """CI mode: the database answers a trivial query."""
    try:
        ping()
    except Exception as exc:  # noqa: BLE001 - any connection problem gets the same fix line
        return CheckResult(False, f"cannot reach the database ({type(exc).__name__})", CI_DB_FIX)
    return CheckResult(True, "database answers SELECT 1")


CI_DB_FIX = "Check the workflow's postgres service and DATABASE_URL (.github/workflows/ci.yml)."


def check_migration(
    current_revision: Callable[[], str | None], head_revision: Callable[[], str]
) -> CheckResult:
    try:
        current = current_revision()
    except Exception as exc:  # noqa: BLE001 - any connection problem gets the same fix line
        return CheckResult(
            False,
            f"cannot read the database's migration version ({type(exc).__name__})",
            "Run `make up`, then `make migrate`.",
        )
    head = head_revision()
    if current == head:
        return CheckResult(True, f"database is at migration head ({head})")
    return CheckResult(
        False,
        f"database is at migration {current or 'none'}, head is {head}",
        "Run `make migrate`.",
    )


def read_env_file() -> str | None:
    return ENV_FILE.read_text(encoding="utf-8") if ENV_FILE.is_file() else None


def database_revision() -> str | None:
    """The dev database's Alembic revision (DATABASE_URL from .env)."""
    from sqlalchemy import create_engine, text

    from poneglyph.config import get_settings

    engine = create_engine(get_settings().database_url, connect_args={"connect_timeout": 3})
    try:
        with engine.connect() as conn:
            return conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    finally:
        engine.dispose()


def ping_database() -> None:
    """SELECT 1 on DATABASE_URL."""
    from sqlalchemy import create_engine, text

    from poneglyph.config import get_settings

    engine = create_engine(get_settings().database_url, connect_args={"connect_timeout": 3})
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    finally:
        engine.dispose()


def alembic_head() -> str:
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    head = ScriptDirectory.from_config(Config(str(ALEMBIC_INI))).get_current_head()
    return head or "none"


def run_checks(checks: list[Callable[[], CheckResult]]) -> int:
    """Print each result; stop at the first failure. Exit code 0 if all passed."""
    for check in checks:
        result = check()
        if result.ok:
            print(f"ok    {result.message}")
            continue
        print(f"FAIL  {result.message}")
        print(f"      fix: {result.fix}")
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the local setup.")
    parser.add_argument("--skip-migration-check", action="store_true")
    parser.add_argument(
        "--ci", action="store_true", help="CI: no Docker Desktop, compose or .env checks"
    )
    args = parser.parse_args(argv)
    checks: list[Callable[[], CheckResult]]
    if args.ci:
        checks = [
            lambda: check_env_var(dict(os.environ)),
            lambda: check_db_reachable(ping_database),
        ]
    else:
        checks = [
            lambda: check_docker(run_command),
            lambda: check_db(run_command),
            lambda: check_env(read_env_file),
        ]
    if not args.skip_migration_check:
        checks.append(lambda: check_migration(database_revision, alembic_head))
    return run_checks(checks)


if __name__ == "__main__":
    raise SystemExit(main())
