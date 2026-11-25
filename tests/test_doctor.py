"""Tests for `make doctor` (poneglyph/doctor.py). Fake runners: Docker is never stopped."""

import json

import pytest

from poneglyph.doctor import (
    CheckResult,
    CommandResult,
    check_db,
    check_docker,
    check_env,
    check_migration,
    run_checks,
)

HEALTHY = json.dumps({"Service": "db", "State": "running", "Health": "healthy"})


def runner(results: dict[str, CommandResult]):  # type: ignore[no-untyped-def]
    def run(args: list[str]) -> CommandResult:
        return results[args[1]]  # "info" or "compose"

    return run


def test_docker_down_gives_the_start_docker_fix() -> None:
    result = check_docker(runner({"info": CommandResult(1, "")}))
    assert not result.ok
    assert "open -a Docker" in result.fix


def test_db_unhealthy_or_missing_gives_make_up() -> None:
    starting = json.dumps({"Service": "db", "State": "running", "Health": "starting"})
    for stdout in (starting, ""):
        result = check_db(runner({"compose": CommandResult(0, stdout)}))
        assert not result.ok
        assert "make up" in result.fix


def test_db_healthy_passes_for_line_and_array_output() -> None:
    for stdout in (HEALTHY, f"[{HEALTHY}]"):
        assert check_db(runner({"compose": CommandResult(0, stdout)})).ok


@pytest.mark.parametrize(
    ("env_text", "ok", "fix_part"),
    [
        (None, False, "cp .env.example .env"),
        ("POSTGRES_USER=x\n", False, "PONEGLYPH_ENV=dev"),
        ("POSTGRES_USER=x\nPONEGLYPH_ENV=dev\n", True, ""),
    ],
)
def test_env_check(env_text: str | None, ok: bool, fix_part: str) -> None:
    result = check_env(lambda: env_text)
    assert result.ok is ok
    assert fix_part in result.fix


def test_migration_behind_or_unreachable() -> None:
    behind = check_migration(lambda: "0003", lambda: "0004")
    assert not behind.ok and "make migrate" in behind.fix

    def unreachable() -> str | None:
        raise ConnectionError("refused")

    down = check_migration(unreachable, lambda: "0004")
    assert not down.ok and "make up" in down.fix

    assert check_migration(lambda: "0004", lambda: "0004").ok


def test_run_checks_stops_at_first_failure_with_one_fix_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    called: list[str] = []

    def failing() -> CheckResult:
        called.append("failing")
        return CheckResult(False, "Docker is not running", "Start Docker Desktop.")

    def never() -> CheckResult:
        called.append("never")
        return CheckResult(True, "x")

    exit_code = run_checks([failing, never])

    out = capsys.readouterr().out
    assert exit_code == 1
    assert called == ["failing"]
    assert out.count("fix:") == 1
    assert "FAIL  Docker is not running" in out


# --- CI mode (P20) ---------------------------------------------------------------------


def test_ci_env_var_check() -> None:
    from poneglyph.doctor import check_env_var

    assert check_env_var({"PONEGLYPH_ENV": "ci"}).ok
    for environ in ({}, {"PONEGLYPH_ENV": "  "}):
        result = check_env_var(environ)
        assert not result.ok and "ci.yml" in result.fix


def test_ci_db_reachable_check() -> None:
    from poneglyph.doctor import check_db_reachable

    assert check_db_reachable(lambda: None).ok

    def refused() -> None:
        raise ConnectionError("refused")

    down = check_db_reachable(refused)
    assert not down.ok and "postgres service" in down.fix


def test_ci_mode_never_calls_docker_or_reads_env_file(monkeypatch: pytest.MonkeyPatch) -> None:
    from poneglyph import doctor

    def forbidden(*_: object) -> CommandResult:
        raise AssertionError("--ci must not run docker or read .env")

    monkeypatch.setattr(doctor, "run_command", forbidden)
    monkeypatch.setattr(doctor, "read_env_file", forbidden)
    monkeypatch.setattr(doctor, "ping_database", lambda: None)
    monkeypatch.setenv("PONEGLYPH_ENV", "ci")
    assert doctor.main(["--ci", "--skip-migration-check"]) == 0
