"""The held-out test set's lock (ADR 0006): `eval/locked.sha256` lists the sha256 of every file
in `eval/claims/test/`, one `<sha256>  <path>` line each, sorted by path (the format
`shasum -a 256` prints, so `shasum -a 256 -c eval/locked.sha256` checks it by hand too).

- `check(root)`: problems, or [] when the lock matches (or neither the folder nor the lock
  exists yet). CI runs it (`make test-lock`); the harness refuses `--split test` on a problem.
- `check_range(root, "BASE..HEAD")`: once the lock exists at BASE, every commit in the range
  that touches the test folder or the lock must have a message starting "UNLOCK-TEST:" and a
  reason (CLAUDE.md rule 10). Creating the test set and its first lock needs no unlock. CI
  runs it on a pull request's commits and on each push to main.
- `--write`: writes the lock. It refuses if one exists: to change a locked test set, delete
  the lock, rewrite it, and commit both with "UNLOCK-TEST: <reason>".

Usage: `uv run python -m poneglyph.evaluation.lock [--range BASE..HEAD]` (check) or `--write`.
"""

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = Path("eval/claims/test")
LOCK_FILE = Path("eval/locked.sha256")


def lock_lines(root: Path) -> list[str]:
    """`<sha256>  <path>` for every file under the test folder, sorted by path."""
    folder = root / TEST_DIR
    lines = []
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{digest}  {path.relative_to(root).as_posix()}")
    return lines


def check(root: Path = REPO_ROOT) -> list[str]:
    """What is wrong with the lock, or [] if it matches the test files."""
    folder, lock = root / TEST_DIR, root / LOCK_FILE
    if not folder.exists() and not lock.exists():
        return []  # no test set yet
    if not lock.exists():
        return [f"{TEST_DIR} exists but {LOCK_FILE} doesn't: the test set isn't locked"]
    if not folder.exists():
        return [f"{LOCK_FILE} exists but {TEST_DIR} doesn't"]
    expected = lock.read_text(encoding="utf-8").splitlines()
    actual = lock_lines(root)
    problems = [f"changed or added since the lock: {x}" for x in actual if x not in expected]
    problems += [f"in the lock but not on disk: {x}" for x in expected if x not in actual]
    return problems


UNLOCK_PREFIX = "UNLOCK-TEST:"


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=False
    )


def check_range(root: Path, commits: str) -> list[str]:
    """Commits in `commits` ("BASE..HEAD") that change a locked test set without an
    "UNLOCK-TEST: <reason>" message. [] if the lock didn't exist at BASE."""
    base = commits.split("..", 1)[0]
    if _git(root, "cat-file", "-e", f"{base}:{LOCK_FILE.as_posix()}").returncode != 0:
        return []  # not locked yet at the start of the range: creating it is allowed
    log = _git(
        root,
        "log",
        "--format=%h%x09%s",
        commits,
        "--",
        TEST_DIR.as_posix(),
        LOCK_FILE.as_posix(),
    )
    if log.returncode != 0:
        return [f"git log {commits} failed: {log.stderr.strip()}"]
    problems = []
    for line in log.stdout.splitlines():
        sha, _, subject = line.partition("\t")
        reason = subject[len(UNLOCK_PREFIX) :].strip() if subject.startswith(UNLOCK_PREFIX) else ""
        if not reason:
            problems.append(
                f"{sha} changes the locked test set; its message must start with "
                f'"{UNLOCK_PREFIX}" and give a reason: {subject!r}'
            )
    return problems


def write(root: Path = REPO_ROOT) -> Path:
    lock = root / LOCK_FILE
    if lock.exists():
        raise FileExistsError(
            f"{LOCK_FILE} already exists. Changing a locked test set is a decision: delete the "
            "lock by hand, say why in docs/devlog.md, then write it again."
        )
    lines = lock_lines(root)
    if not lines:
        raise FileNotFoundError(f"no files under {TEST_DIR}")
    lock.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lock


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check (or write, once) the test-set lock.")
    parser.add_argument("--write", action="store_true", help="write the lock (none may exist)")
    parser.add_argument("--range", help="BASE..HEAD: changes after the lock need UNLOCK-TEST:")
    args = parser.parse_args(argv)
    if args.write:
        lock = write()
        print(f"wrote {lock.relative_to(REPO_ROOT)} ({len(lock_lines(REPO_ROOT))} files)")
        return 0
    problems = check()
    if args.range:
        problems += check_range(REPO_ROOT, args.range)
    for problem in problems:
        print(f"FAIL  {problem}")
    if not problems:
        state = "locked and unchanged" if (REPO_ROOT / LOCK_FILE).exists() else "no test set yet"
        print(f"ok    test set: {state}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
