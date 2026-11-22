"""Source registry: register every file in data/raw/manifest.json as a row in `sources`.

For each manifest entry, the file's SHA-256 is recomputed and:
  - if it differs from the manifest's sha256: refuse (the file changed after it was recorded);
  - if a source with that SHA-256 exists: reuse it (registering twice creates one row);
  - if a source with the same data/raw path but another SHA-256 exists: refuse;
  - otherwise: create the source row.
A refusal prints both hashes and the caller rolls back the whole run.
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from poneglyph.db.models import Source

SHA256_PATTERN = r"^[0-9a-f]{64}$"


class ManifestEntry(BaseModel):
    """One entry of data/raw/manifest.json."""

    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1)
    publisher: str = Field(min_length=1)
    title: str = Field(min_length=1)
    page_url: str = Field(min_length=1)
    file_url: str = Field(min_length=1)
    release_label: str = Field(min_length=1)
    retrieved_at: datetime
    sha256: str = Field(pattern=SHA256_PATTERN)
    licence_url: str = Field(min_length=1)
    licence_text: str = Field(min_length=1)
    notes: str | None = None


class SourceConflictError(Exception):
    """A file can't be registered: it changed, is missing, or its path is taken."""


class RegisterAction(StrEnum):
    CREATED = "created"
    REUSED = "reused"


@dataclass(frozen=True)
class RegisterOutcome:
    path: str
    action: RegisterAction
    source_id: int
    sha256: str


def load_manifest(manifest: Path) -> list[ManifestEntry]:
    """Read and validate data/raw/manifest.json."""
    entries = json.loads(manifest.read_text(encoding="utf-8"))
    return [ManifestEntry.model_validate(entry) for entry in entries]


def sha256_file(path: Path) -> str:
    """SHA-256 of a file's bytes, read in 1 MiB chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def register_entry(session: Session, entry: ManifestEntry, repo_root: Path) -> RegisterOutcome:
    """Register one manifest entry. Raises SourceConflictError instead of guessing."""
    file_path = repo_root / entry.path
    if not file_path.is_file():
        raise SourceConflictError(f"{entry.path}: file not found")

    actual = sha256_file(file_path)
    if actual != entry.sha256:
        raise SourceConflictError(
            f"{entry.path}: file does not match the manifest\n"
            f"  manifest sha256: {entry.sha256}\n"
            f"  file sha256:     {actual}"
        )

    existing = session.scalar(select(Source).where(Source.sha256 == actual))
    if existing is not None:
        return RegisterOutcome(entry.path, RegisterAction.REUSED, existing.id, actual)

    same_path = session.scalar(select(Source).where(Source.raw_path == entry.path))
    if same_path is not None:
        raise SourceConflictError(
            f"{entry.path}: this path is already registered with a different file\n"
            f"  registered sha256: {same_path.sha256}\n"
            f"  file sha256:       {actual}"
        )

    source = Source(
        publisher=entry.publisher,
        title=entry.title,
        url=entry.file_url,
        licence_text=entry.licence_text,
        release_label=entry.release_label,
        original_filename=Path(entry.path).name,
        sha256=actual,
        retrieved_at=entry.retrieved_at,
        notes=entry.notes,
        raw_path=entry.path,
    )
    session.add(source)
    session.flush()
    return RegisterOutcome(entry.path, RegisterAction.CREATED, source.id, actual)


def register_manifest(session: Session, manifest: Path, repo_root: Path) -> list[RegisterOutcome]:
    """Register every manifest entry, in order. Stops at the first conflict (raises)."""
    return [register_entry(session, entry, repo_root) for entry in load_manifest(manifest)]
