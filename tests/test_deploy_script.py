"""deploy/deploy.sh (P23b, ADR 0038), run under bash with fake `docker` and `git` on PATH.

The fakes record every call to a file and keep a tiny state (the checked-out commit, the running
api image), so the tests can assert the order of steps, the rollback, and the pruning without
Docker, a registry or a server. The real behaviour is proven by the rollback drill (devlog P23b).
"""

import hashlib
import os
import subprocess
from pathlib import Path

import pytest

from tests.conftest import REPO_ROOT

SCRIPT = REPO_ROOT / "deploy/deploy.sh"
IMAGE_REPO = "ghcr.io/sanidhya284/poneglyph"
OLD_SHA = "a" * 40
NEW_SHA = "b" * 40
TOKEN = "ghs_fake_token_for_tests_only"

FAKE_DOCKER = r"""#!/bin/bash
# Fake docker: records calls (never the token), simulates pull/compose/health/images.
S="$FAKE_STATE"
case "$1" in
  login)
    read -r tok
    echo "login ghcr.io len=${#tok}" >> "$S/calls"
    [ -n "${FAKE_LOGIN_FAIL:-}" ] && exit 1
    exit 0 ;;
  logout) echo "logout" >> "$S/calls"; exit 0 ;;
  pull) echo "pull ${@: -1}" >> "$S/calls"; exit 0 ;;
  image)
    if [ "$2" = "ls" ]; then cat "$S/tags" 2>/dev/null; exit 0; fi
    if [ "$2" = "rm" ]; then echo "rmi ${@: -1}" >> "$S/calls"; exit 0; fi ;;
  compose)
    args="$*"
    case "$args" in
      *" run --rm migrate"*) echo "migrate image=${PONEGLYPH_IMAGE:-}" >> "$S/calls"; exit 0 ;;
      *" up -d --no-deps api"*)
        echo "up api image=${PONEGLYPH_IMAGE:-} commit=$(cat "$S/head")" >> "$S/calls"
        echo "${PONEGLYPH_IMAGE:-}" > "$S/running"; exit 0 ;;
      *" exec -T api "*)
        running="$(cat "$S/running" 2>/dev/null)"
        case "$running" in *"${FAKE_BAD_IMAGE:-no-bad-image}"*) exit 1 ;; esac
        exit 0 ;;
    esac ;;
esac
echo "unexpected docker $*" >> "$S/calls"
exit 3
"""

FAKE_GIT = r"""#!/bin/bash
# Fake git: `git -C <repo> rev-parse HEAD | fetch | checkout -q --detach <ref>`.
S="$FAKE_STATE"
shift 2  # -C <repo>
case "$1" in
  rev-parse) cat "$S/head"; exit 0 ;;
  fetch) echo "git fetch" >> "$S/calls"; exit 0 ;;
  checkout) echo "${@: -1}" > "$S/head"; echo "git checkout ${@: -1}" >> "$S/calls"; exit 0 ;;
esac
echo "unexpected git $*" >> "$S/calls"
exit 3
"""


def make_root(tmp_path: Path, tags: list[str], current_image: str | None) -> Path:
    root = tmp_path / "opt"
    (root / "repo").mkdir(parents=True)
    (root / "state").mkdir()
    if current_image:
        (root / "state/current-image").write_text(current_image + "\n")
    fake = tmp_path / "fake"
    fake.mkdir()
    (fake / "head").write_text(OLD_SHA + "\n")
    (fake / "tags").write_text("".join(t + "\n" for t in tags))
    (fake / "calls").write_text("")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (("docker", FAKE_DOCKER), ("git", FAKE_GIT)):
        path = bin_dir / name
        path.write_text(body)
        path.chmod(0o755)
    return root


def run(
    tmp_path: Path,
    command: str,
    stdin: str = TOKEN + "\n",
    tags: list[str] | None = None,
    current_image: str | None = f"{IMAGE_REPO}:{OLD_SHA}",
    **env: str,
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    root = make_root(tmp_path, tags or [], current_image)
    environment = {
        "PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin",
        "PONEGLYPH_ROOT": str(root),
        "FAKE_STATE": str(tmp_path / "fake"),
        "SSH_ORIGINAL_COMMAND": command,
        "HEALTH_TIMEOUT": "2",
        "HEALTH_INTERVAL": "0",
        "HOME": str(tmp_path),
        **env,
    }
    done = subprocess.run(
        ["bash", str(SCRIPT)],
        input=stdin,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    calls = (tmp_path / "fake/calls").read_text().splitlines()
    return done, calls


def state(tmp_path: Path, name: str) -> str | None:
    path = tmp_path / "opt/state" / name
    return path.read_text().strip() if path.exists() else None


@pytest.mark.parametrize(
    "command",
    [
        "",
        "deploy",
        NEW_SHA.upper(),
        NEW_SHA[:39],
        NEW_SHA + "0",
        f"{NEW_SHA} ; rm -rf /",
        f"{NEW_SHA}\nid",
        "../" + NEW_SHA[:37],
    ],
    ids=["empty", "word", "upper", "short", "long", "injection", "newline", "path"],
)
def test_anything_but_one_sha_is_refused_before_any_call(tmp_path: Path, command: str) -> None:
    done, calls = run(tmp_path, command)
    assert done.returncode == 2
    assert "refused" in done.stdout
    assert calls == []


def test_no_token_is_refused(tmp_path: Path) -> None:
    done, calls = run(tmp_path, NEW_SHA, stdin="")
    assert done.returncode == 2 and "no registry token" in done.stdout
    assert calls == []


def test_happy_path_pulls_migrates_switches_and_records(tmp_path: Path) -> None:
    done, calls = run(tmp_path, NEW_SHA)
    new = f"{IMAGE_REPO}:{NEW_SHA}"
    assert done.returncode == 0, done.stdout + done.stderr
    assert calls == [
        f"login ghcr.io len={len(TOKEN)}",
        f"pull {new}",
        "logout",
        "git fetch",
        f"git checkout {NEW_SHA}",
        f"migrate image={new}",
        f"git checkout {NEW_SHA}",
        f"up api image={new} commit={NEW_SHA}",
    ]
    assert state(tmp_path, "current-sha") == NEW_SHA
    assert state(tmp_path, "current-image") == new
    assert f"DEPLOYED {NEW_SHA}" in done.stdout


def test_the_token_is_never_written_anywhere(tmp_path: Path) -> None:
    done, calls = run(tmp_path, NEW_SHA)
    log = (tmp_path / "opt/state/deploy.log").read_text()
    for text in (done.stdout, done.stderr, log, "\n".join(calls)):
        assert TOKEN not in text


def test_unhealthy_api_rolls_back_to_the_previous_image_and_commit(tmp_path: Path) -> None:
    old = f"{IMAGE_REPO}:{OLD_SHA}"
    new = f"{IMAGE_REPO}:{NEW_SHA}"
    done, calls = run(tmp_path, NEW_SHA, FAKE_BAD_IMAGE=NEW_SHA)
    assert done.returncode == 1
    assert calls[-2:] == [f"git checkout {OLD_SHA}", f"up api image={old} commit={OLD_SHA}"]
    assert f"up api image={new} commit={NEW_SHA}" in calls
    assert "ROLLING BACK" in done.stdout and "ROLLED BACK" in done.stdout
    assert state(tmp_path, "current-image") == old  # unchanged
    assert state(tmp_path, "current-sha") is None


def test_first_automated_deploy_rolls_back_to_the_hand_loaded_image(tmp_path: Path) -> None:
    done, calls = run(tmp_path, NEW_SHA, current_image=None, FAKE_BAD_IMAGE=NEW_SHA)
    assert done.returncode == 1
    assert calls[-1] == f"up api image=poneglyph:prod commit={OLD_SHA}"


def test_keeps_the_three_newest_tags_and_never_the_current_or_previous(tmp_path: Path) -> None:
    newest_first = [NEW_SHA, "c" * 40, "d" * 40, "e" * 40, OLD_SHA, "f" * 40]
    done, calls = run(tmp_path, NEW_SHA, tags=newest_first)
    assert done.returncode == 0, done.stdout + done.stderr
    removed = [c.removeprefix("rmi ") for c in calls if c.startswith("rmi ")]
    assert removed == [f"{IMAGE_REPO}:{'e' * 40}", f"{IMAGE_REPO}:{'f' * 40}"]
    # OLD_SHA (the previous image) is older than the three newest but is never removed.


def test_script_is_executable_and_strict() -> None:
    text = SCRIPT.read_text(encoding="utf-8")
    assert os.access(SCRIPT, os.X_OK)
    assert "set -euo pipefail" in text
    assert text.startswith("#!/usr/bin/env bash")


def script_sha256() -> str:
    return hashlib.sha256(SCRIPT.read_bytes()).hexdigest()


def test_sha256_command_prints_the_installed_files_hash_and_does_nothing_else(
    tmp_path: Path,
) -> None:
    done, calls = run(tmp_path, "sha256", stdin="")
    assert done.returncode == 0, done.stdout + done.stderr
    assert f"deploy.sh sha256 {script_sha256()}" in done.stdout
    assert calls == []


def test_every_run_prints_its_hash_first(tmp_path: Path) -> None:
    done, _ = run(tmp_path, NEW_SHA)
    first = done.stdout.splitlines()[0]
    assert first.endswith(f"deploy: deploy.sh sha256 {script_sha256()}")
