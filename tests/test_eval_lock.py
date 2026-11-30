"""The test-set lock (ADR 0006): CI fails if a locked test file changes, appears or goes away.
Only temporary folders here: the real eval/claims/test and eval/locked.sha256 are never touched
(CLAUDE.md rule 10)."""

import subprocess
from pathlib import Path

import pytest

from poneglyph.evaluation.lock import LOCK_FILE, TEST_DIR, check, check_range, write


def make_test_set(tmp_path: Path, files: dict[str, str]) -> Path:
    folder = tmp_path / TEST_DIR
    folder.mkdir(parents=True)
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")
    return tmp_path


def test_nothing_yet_is_fine(tmp_path: Path) -> None:
    assert check(tmp_path) == []


def test_an_unlocked_test_folder_fails(tmp_path: Path) -> None:
    root = make_test_set(tmp_path, {"test-0001.yaml": "a"})
    assert check(root) == [f"{TEST_DIR} exists but {LOCK_FILE} doesn't: the test set isn't locked"]


def test_lock_then_any_change_fails(tmp_path: Path) -> None:
    root = make_test_set(tmp_path, {"test-0001.yaml": "a", "test-0002.yaml": "b"})
    write(root)
    assert check(root) == []
    (root / TEST_DIR / "test-0001.yaml").write_text("a changed", encoding="utf-8")
    assert any("changed or added" in p for p in check(root))


def test_an_added_or_removed_file_fails(tmp_path: Path) -> None:
    root = make_test_set(tmp_path, {"test-0001.yaml": "a"})
    write(root)
    (root / TEST_DIR / "test-0002.yaml").write_text("new", encoding="utf-8")
    assert any("changed or added" in p for p in check(root))
    (root / TEST_DIR / "test-0002.yaml").unlink()
    (root / TEST_DIR / "test-0001.yaml").unlink()
    assert any("not on disk" in p for p in check(root))


def test_the_lock_is_written_once(tmp_path: Path) -> None:
    root = make_test_set(tmp_path, {"test-0001.yaml": "a"})
    write(root)
    with pytest.raises(FileExistsError):
        write(root)


def test_the_lock_uses_shasum_format(tmp_path: Path) -> None:
    root = make_test_set(tmp_path, {"test-0001.yaml": "a"})
    line = write(root).read_text(encoding="utf-8").strip()
    digest, path = line.split("  ")
    assert len(digest) == 64 and path == f"{TEST_DIR.as_posix()}/test-0001.yaml"


def test_the_repo_lock_is_consistent() -> None:
    # The real repository: passes with no test set yet, and once locked while unchanged.
    assert check() == []


# --- after the lock: changes need an "UNLOCK-TEST:" commit (CLAUDE.md rule 10) ------------


def git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "t@example.org")
    git(tmp_path, "config", "user.name", "t")
    (tmp_path / "README").write_text("x", encoding="utf-8")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "start")
    return tmp_path


def commit(root: Path, message: str) -> str:
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)
    return git(root, "rev-parse", "HEAD")


def test_creating_the_test_set_and_its_lock_needs_no_unlock(tmp_path: Path) -> None:
    root = repo(tmp_path)
    base = git(root, "rev-parse", "HEAD")
    make_test_set(root, {"test-0001.yaml": "a"})
    write(root)
    head = commit(root, "Test set: 22 claims and the lock")
    assert check_range(root, f"{base}..{head}") == []


def test_a_change_after_the_lock_without_unlock_fails(tmp_path: Path) -> None:
    root = repo(tmp_path)
    make_test_set(root, {"test-0001.yaml": "a"})
    write(root)
    base = commit(root, "lock")
    (root / TEST_DIR / "test-0001.yaml").write_text("tuned", encoding="utf-8")
    (root / LOCK_FILE).unlink()
    write(root)
    head = commit(root, "Fix a test claim")
    problems = check_range(root, f"{base}..{head}")
    assert problems and "UNLOCK-TEST:" in problems[0]


def test_an_unlock_commit_with_a_reason_passes(tmp_path: Path) -> None:
    root = repo(tmp_path)
    make_test_set(root, {"test-0001.yaml": "a"})
    write(root)
    base = commit(root, "lock")
    (root / TEST_DIR / "test-0002.yaml").write_text("friend claim", encoding="utf-8")
    (root / LOCK_FILE).unlink()
    write(root)
    head = commit(root, "UNLOCK-TEST: add the friend's 10 blind claims")
    assert check_range(root, f"{base}..{head}") == []


def test_an_unlock_prefix_without_a_reason_fails(tmp_path: Path) -> None:
    root = repo(tmp_path)
    make_test_set(root, {"test-0001.yaml": "a"})
    write(root)
    base = commit(root, "lock")
    (root / TEST_DIR / "test-0001.yaml").write_text("b", encoding="utf-8")
    (root / LOCK_FILE).unlink()
    write(root)
    head = commit(root, "UNLOCK-TEST:")
    assert check_range(root, f"{base}..{head}")


def test_commits_that_dont_touch_the_test_set_need_nothing(tmp_path: Path) -> None:
    root = repo(tmp_path)
    make_test_set(root, {"test-0001.yaml": "a"})
    write(root)
    base = commit(root, "lock")
    (root / "README").write_text("y", encoding="utf-8")
    head = commit(root, "docs")
    assert check_range(root, f"{base}..{head}") == []
