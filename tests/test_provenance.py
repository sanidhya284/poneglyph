"""Tests for the source registry (P06): poneglyph/ingest/provenance.py and the CLI."""

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, create_engine, func, select
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from poneglyph import cli
from poneglyph.db.models import Source
from poneglyph.ingest.provenance import (
    RegisterAction,
    SourceConflictError,
    load_manifest,
    register_manifest,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_PATH = "data/raw/test/file.bin"


def write_raw_file(root: Path, content: bytes) -> str:
    """Write a raw file under root and return its SHA-256."""
    path = root / RAW_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return hashlib.sha256(content).hexdigest()


def write_manifest(root: Path, sha256: str) -> Path:
    entry: dict[str, Any] = {
        "path": RAW_PATH,
        "publisher": "Test publisher",
        "title": "Test title",
        "page_url": "https://example.invalid/page",
        "file_url": "https://example.invalid/file.bin",
        "release_label": "Test release",
        "retrieved_at": "2026-01-01T00:00:00Z",
        "sha256": sha256,
        "licence_url": "https://example.invalid/licence",
        "licence_text": "Test licence",
        "notes": None,
    }
    manifest = root / "data" / "raw" / "manifest.json"
    manifest.write_text(json.dumps([entry]), encoding="utf-8")
    return manifest


@pytest.fixture
def engine(migrated_db_url: str) -> Iterator[Engine]:
    test_engine = create_engine(migrated_db_url)
    yield test_engine
    test_engine.dispose()


def source_count(engine: Engine) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(Source)) or 0


def register(engine: Engine, manifest: Path, root: Path) -> list[RegisterAction]:
    with Session(engine) as session, session.begin():
        return [o.action for o in register_manifest(session, manifest, root)]


def test_registering_twice_creates_one_row(engine: Engine, tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, write_raw_file(tmp_path, b"original bytes"))

    first = register(engine, manifest, tmp_path)
    second = register(engine, manifest, tmp_path)

    assert first == [RegisterAction.CREATED]
    assert second == [RegisterAction.REUSED]
    assert source_count(engine) == 1


def test_registered_row_records_provenance(engine: Engine, tmp_path: Path) -> None:
    sha = write_raw_file(tmp_path, b"original bytes")
    register(engine, write_manifest(tmp_path, sha), tmp_path)

    with Session(engine) as session:
        source = session.scalars(select(Source)).one()

    assert (source.sha256, source.raw_path, source.original_filename) == (
        sha,
        RAW_PATH,
        "file.bin",
    )
    assert source.url == "https://example.invalid/file.bin"


def test_a_changed_byte_is_refused(engine: Engine, tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, write_raw_file(tmp_path, b"original bytes"))
    changed_sha = write_raw_file(tmp_path, b"original byteZ")  # one byte differs

    with pytest.raises(SourceConflictError) as excinfo:
        register(engine, manifest, tmp_path)

    message = str(excinfo.value)
    assert "does not match the manifest" in message
    assert changed_sha in message
    assert hashlib.sha256(b"original bytes").hexdigest() in message
    assert source_count(engine) == 0


def test_same_path_with_a_different_hash_is_refused(engine: Engine, tmp_path: Path) -> None:
    old_sha = write_raw_file(tmp_path, b"version one")
    register(engine, write_manifest(tmp_path, old_sha), tmp_path)
    new_sha = write_raw_file(tmp_path, b"version two")
    manifest = write_manifest(tmp_path, new_sha)  # manifest updated, path unchanged

    with pytest.raises(SourceConflictError) as excinfo:
        register(engine, manifest, tmp_path)

    message = str(excinfo.value)
    assert "already registered with a different file" in message
    assert old_sha in message and new_sha in message
    assert source_count(engine) == 1


def test_missing_file_is_refused(engine: Engine, tmp_path: Path) -> None:
    (tmp_path / "data" / "raw").mkdir(parents=True, exist_ok=True)
    manifest = write_manifest(tmp_path, "0" * 64)

    with pytest.raises(SourceConflictError, match="file not found"):
        register(engine, manifest, tmp_path)


def test_committed_manifest_is_valid() -> None:
    entries = load_manifest(REPO_ROOT / "data" / "raw" / "manifest.json")

    assert entries, "manifest should not be empty"
    assert len({e.path for e in entries}) == len(entries)


def test_cli_register_twice_then_refuse_changed_byte(
    migrated_db_url: str, engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest = write_manifest(tmp_path, write_raw_file(tmp_path, b"original bytes"))
    monkeypatch.setenv("DATABASE_URL", migrated_db_url)
    cli.get_settings.cache_clear()
    runner = CliRunner()
    args = ["ingest", "register", "--manifest", str(manifest), "--repo-root", str(tmp_path)]
    try:
        first = runner.invoke(cli.app, args)
        second = runner.invoke(cli.app, args)
        write_raw_file(tmp_path, b"original byteZ")
        third = runner.invoke(cli.app, args)
    finally:
        cli.get_settings.cache_clear()

    assert first.exit_code == 0, first.output
    assert "1 created, 0 reused" in first.output
    assert second.exit_code == 0, second.output
    assert "0 created, 1 reused" in second.output
    assert third.exit_code == 1
    assert "refused" in third.output and "does not match the manifest" in third.output
    assert source_count(engine) == 1
