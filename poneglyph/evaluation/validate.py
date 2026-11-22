"""Validate eval claim files: `make validate-claims`.

Usage:
    python -m poneglyph.evaluation.validate eval/claims [--manifest data/raw/manifest.json]

Checks every *.yaml / *.yml file in <claims dir>/dev and <claims dir>/test (read only;
test files are never modified). Beyond the model in claim_file.py it checks that:
  - the id equals the file name (without extension),
  - ids are unique across all files,
  - each expected_evidence source is a path listed in data/raw/manifest.json.
Prints one line per error and a summary. Exit code 0 if no errors, else 1.
"""

import argparse
import json
from pathlib import Path

import yaml
from pydantic import ValidationError

from poneglyph.evaluation.claim_file import ClaimFile

SPLITS = ("dev", "test")
DEFAULT_MANIFEST = Path("data/raw/manifest.json")


def load_manifest_paths(manifest: Path) -> set[str]:
    """The `path` of every entry in data/raw/manifest.json."""
    entries = json.loads(manifest.read_text(encoding="utf-8"))
    return {str(entry["path"]) for entry in entries}


def claim_files(claims_dir: Path) -> list[Path]:
    """All claim files in the dev and test splits, in a stable order."""
    files: list[Path] = []
    for split in SPLITS:
        folder = claims_dir / split
        if folder.is_dir():
            files.extend(sorted([*folder.glob("*.yaml"), *folder.glob("*.yml")]))
    return files


def format_validation_error(error: ValidationError) -> list[str]:
    """One readable line per Pydantic error: 'field.path: message'."""
    lines: list[str] = []
    for item in error.errors():
        location = ".".join(str(part) for part in item["loc"]) or "<claim>"
        lines.append(f"{location}: {item['msg']}")
    return lines


def validate_file(path: Path, manifest_paths: set[str]) -> tuple[ClaimFile | None, list[str]]:
    """Parse and check one claim file. Returns the claim (if it parsed) and its errors."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        return None, [f"not valid YAML: {exc}"]
    if not isinstance(data, dict):
        return None, ["top level must be a mapping of field: value"]

    try:
        claim = ClaimFile.model_validate(data)
    except ValidationError as exc:
        return None, format_validation_error(exc)

    errors: list[str] = []
    if claim.id != path.stem:
        errors.append(f"id: '{claim.id}' does not match file name '{path.stem}'")
    for index, evidence in enumerate(claim.expected_evidence):
        if evidence.source not in manifest_paths:
            errors.append(
                f"expected_evidence.{index}.source: '{evidence.source}' "
                "is not in data/raw/manifest.json"
            )
    return claim, errors


def validate_claims_dir(claims_dir: Path, manifest: Path) -> tuple[int, list[str]]:
    """Check all claim files. Returns (number of files checked, error lines)."""
    manifest_paths = load_manifest_paths(manifest)
    errors: list[str] = []
    first_file_for_id: dict[str, Path] = {}
    files = claim_files(claims_dir)
    for path in files:
        claim, file_errors = validate_file(path, manifest_paths)
        errors.extend(f"{path}: {message}" for message in file_errors)
        if claim is None:
            continue
        if claim.id in first_file_for_id:
            errors.append(
                f"{path}: id: duplicate id '{claim.id}' (also in {first_file_for_id[claim.id]})"
            )
        else:
            first_file_for_id[claim.id] = path
    return len(files), errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate eval claim files (read only).")
    parser.add_argument("claims_dir", type=Path, help="e.g. eval/claims")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    args = parser.parse_args(argv)

    count, errors = validate_claims_dir(args.claims_dir, args.manifest)
    for line in errors:
        print(line)
    print(f"{count} claim file(s) checked, {len(errors)} error(s)")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
