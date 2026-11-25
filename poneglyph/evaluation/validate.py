"""Validate eval claim files: `make validate-claims`.

Usage:
    python -m poneglyph.evaluation.validate eval/claims [--manifest data/raw/manifest.json]

Checks every *.yaml / *.yml file in <claims dir>/dev and <claims dir>/test (read only;
test files are never modified). Beyond the model in claim_file.py it checks that:
  - no value is still the template placeholder "TODO",
  - the id equals the file name (without extension) and has its folder's prefix
    (dev-, test-, syn- for synthetic-eval),
  - every id in eval/claims/smoke.txt is an existing dev claim, and every place in its
    expected_evidence is in the committed PLFS fixtures (CI replays smoke on them, P20),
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

SPLITS = ("dev", "test", "synthetic-eval")
# The id prefix each folder requires (synthetic claims can't pose as dev or test claims).
ID_PREFIX = {"dev": "dev-", "test": "test-", "synthetic-eval": "syn-"}
SMOKE_LIST = "smoke.txt"
DEFAULT_MANIFEST = Path("data/raw/manifest.json")
# CI has only the committed fixtures, so smoke claims may only cite places they contain.
FIXTURE_UR_FILE = Path("tests/fixtures/plfs/plfs_2025_annual_ur.json")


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


def todo_locations(data: object, prefix: str = "") -> list[str]:
    """Dotted paths of every value still equal to "TODO" (a placeholder from a template).
    A free-text field left as TODO would otherwise pass, since "TODO" is a valid string."""
    if isinstance(data, dict):
        return [
            location
            for key, value in data.items()
            for location in todo_locations(value, f"{prefix}{key}.")
        ]
    if isinstance(data, list):
        return [
            location
            for index, value in enumerate(data)
            for location in todo_locations(value, f"{prefix}{index}.")
        ]
    return [prefix.rstrip(".")] if data == "TODO" else []


def validate_file(path: Path, manifest_paths: set[str]) -> tuple[ClaimFile | None, list[str]]:
    """Parse and check one claim file. Returns the claim (if it parsed) and its errors."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        return None, [f"not valid YAML: {exc}"]
    if not isinstance(data, dict):
        return None, ["top level must be a mapping of field: value"]

    todos = [f"{location}: still TODO" for location in todo_locations(data)]
    try:
        claim = ClaimFile.model_validate(data)
    except ValidationError as exc:
        reported = {line.split(":")[0] for line in todos}
        others = [e for e in format_validation_error(exc) if e.split(":")[0] not in reported]
        return None, todos + others
    if todos:
        return None, todos

    errors: list[str] = []
    if claim.id != path.stem:
        errors.append(f"id: '{claim.id}' does not match file name '{path.stem}'")
    prefix = ID_PREFIX.get(path.parent.name)
    if prefix is not None and not claim.id.startswith(prefix):
        errors.append(f"id: '{claim.id}' must start with '{prefix}' in {path.parent.name}/")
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
    errors.extend(smoke_list_errors(claims_dir))
    errors.extend(smoke_place_errors(claims_dir, FIXTURE_UR_FILE))
    return len(files), errors


def read_smoke_list(claims_dir: Path) -> list[str]:
    """Claim ids in eval/claims/smoke.txt (one per line; blank lines and # comments ignored)."""
    path = claims_dir / SMOKE_LIST
    if not path.is_file():
        return []
    ids: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.split("#", 1)[0].strip()
        if text:
            ids.append(text)
    return ids


def smoke_list_errors(claims_dir: Path) -> list[str]:
    """Every smoke id must be a dev claim that exists (the smoke set stays in the dev split)."""
    dev = claims_dir / "dev"
    errors: list[str] = []
    seen: set[str] = set()
    for claim_id in read_smoke_list(claims_dir):
        if claim_id in seen:
            errors.append(f"{SMOKE_LIST}: duplicate id '{claim_id}'")
        seen.add(claim_id)
        if not claim_id.startswith("dev-"):
            errors.append(f"{SMOKE_LIST}: '{claim_id}' is not a dev claim id")
        elif not any((dev / f"{claim_id}{ext}").is_file() for ext in (".yaml", ".yml")):
            errors.append(f"{SMOKE_LIST}: '{claim_id}' has no file in {dev}")
    return errors


def smoke_evidence_places(claims_dir: Path) -> dict[str, set[str]]:
    """Each smoke claim's expected_evidence places (claims that don't parse are skipped;
    validate_file reports those)."""
    places: dict[str, set[str]] = {}
    for claim_id in read_smoke_list(claims_dir):
        path = claims_dir / "dev" / f"{claim_id}.yaml"
        if not path.is_file():
            continue
        try:
            claim = ClaimFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        except (yaml.YAMLError, ValidationError):
            continue
        places[claim_id] = {evidence.place for evidence in claim.expected_evidence}
    return places


def fixture_states(fixture_file: Path) -> set[str]:
    """The `state` values present in a PLFS fixture file."""
    document = json.loads(fixture_file.read_text(encoding="utf-8"))
    return {str(record["state"]) for record in document["data"]}


def smoke_place_errors(claims_dir: Path, fixture_file: Path) -> list[str]:
    """Every smoke claim's evidence place must be in the committed fixtures."""
    places = smoke_evidence_places(claims_dir)
    if not places:
        return []
    states = fixture_states(fixture_file)
    return [
        f"{SMOKE_LIST}: '{claim_id}' cites '{place}', which is not in the PLFS fixtures; "
        "rerun `uv run python scripts/make_test_fixtures.py` (needs data/raw)"
        for claim_id, claim_places in sorted(places.items())
        for place in sorted(claim_places - states)
    ]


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
