"""The test-set lock (ADR 0006): CI fails if a locked test file changes, appears or goes away.
Only temporary folders here: the real eval/claims/test and eval/locked.sha256 are never touched
(CLAUDE.md rule 10)."""

from pathlib import Path

import pytest

from poneglyph.evaluation.lock import LOCK_FILE, TEST_DIR, check, write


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
