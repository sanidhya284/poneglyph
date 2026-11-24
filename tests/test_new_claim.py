"""`make new-claim` scaffold (P12): right template, next id, no overwrite, nothing invented."""

import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml

from poneglyph.evaluation.claim_file import Tag
from poneglyph.evaluation.new_claim import (
    ALLOWED_VALUES,
    GUIDE_SLOTS,
    create_claim_file,
    main,
    next_free_id,
)
from tests.conftest import REPO_ROOT

GUIDE = (REPO_ROOT / "eval/claims/GUIDE.md").read_text(encoding="utf-8")
MANIFEST = REPO_ROOT / "data/raw/manifest.json"


@pytest.fixture
def claims_dir(tmp_path: Path) -> Path:
    """A throwaway claims folder with the real templates (never the repo's dev/)."""
    shutil.copytree(REPO_ROOT / "eval/claims/templates", tmp_path / "templates")
    (tmp_path / "dev").mkdir()
    return tmp_path


def slot(label: str) -> int:
    return next(i for i, s in enumerate(GUIDE_SLOTS) if s.label == label)


def scripted(*answers: str) -> Iterator[str]:
    return iter(answers)


def run(claims_dir: Path, *answers: str) -> int:
    replies = scripted(*answers)
    return main(lambda _prompt: next(replies), claims_dir, MANIFEST)


def test_every_slot_quotes_the_guide_and_there_are_22() -> None:
    assert len(GUIDE_SLOTS) == 22
    for s in GUIDE_SLOTS:
        assert s.description in GUIDE, s.label
        for tag in s.tags:
            assert f"`{tag.value}`" in GUIDE, (s.label, tag)
        if s.rule is not None:
            assert s.rule.value in GUIDE, s.label


def test_next_free_id(claims_dir: Path) -> None:
    assert next_free_id(claims_dir / "dev") == "dev-0001"
    (claims_dir / "dev" / "dev-0007.yaml").write_text("x", encoding="utf-8")
    assert next_free_id(claims_dir / "dev") == "dev-0008"


def test_creates_the_file_with_only_the_fixed_fields(claims_dir: Path) -> None:
    assert run(claims_dir, str(slot("MISLEADING 1") + 1), "y") == 0
    path = claims_dir / "dev" / "dev-0001.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))

    assert data["id"] == "dev-0001"
    assert data["expected_verdict"] == "MISLEADING_WITHOUT_CONTEXT"
    assert data["expected_misleading_rule"] == "M3_age_group"
    assert data["tags"] == [Tag.AGE_GROUP_MISMATCH.value]
    # Nothing about the claim itself is filled in.
    assert data["text"] == "TODO"
    assert set(data["expected_fields"].values()) == {"TODO"}
    for row in data["expected_evidence"]:
        assert row["source"] == row["place"] == row["period"] == "TODO"


@pytest.mark.parametrize(
    ("label", "template_marker"),
    [
        ("SUPPORTED 3", "a claim that states a number"),
        ("MISLEADING 2", "a real number attached to the wrong context"),
        ("NOT_VERIFIABLE 2", "expected_evidence stays empty"),
        ("OUT_OF_SCOPE", "expected_evidence stays empty"),
    ],
)
def test_uses_the_right_template(claims_dir: Path, label: str, template_marker: str) -> None:
    s = GUIDE_SLOTS[slot(label)]
    path = create_claim_file(s, claims_dir, "dev-0001")
    text = path.read_text(encoding="utf-8")
    template = (claims_dir / "templates" / s.template).read_text(encoding="utf-8")
    assert template_marker in template
    assert yaml.safe_load(text)["expected_verdict"] == s.verdict.value


def test_lists_allowed_values_from_the_enums(claims_dir: Path) -> None:
    path = create_claim_file(GUIDE_SLOTS[0], claims_dir, "dev-0001")
    text = path.read_text(encoding="utf-8")
    for field, enum in ALLOWED_VALUES:
        assert f"#   {field}:" in text
        assert next(iter(enum)).value in text
    [rule_line] = [ln for ln in text.splitlines() if ln.startswith("#   expected_misleading_rule:")]
    assert "M6b_state_as_national" not in rule_line  # disabled in v1 (ADR 0016)


def test_slot_without_fixed_tags_keeps_them_empty(claims_dir: Path) -> None:
    path = create_claim_file(GUIDE_SLOTS[slot("SUPPORTED 1")], claims_dir, "dev-0001")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert data["tags"] == [] and data["expected_misleading_rule"] is None


def test_refuses_to_overwrite(claims_dir: Path) -> None:
    create_claim_file(GUIDE_SLOTS[0], claims_dir, "dev-0001")
    with pytest.raises(FileExistsError):
        create_claim_file(GUIDE_SLOTS[0], claims_dir, "dev-0001")


@pytest.mark.parametrize("answers", [("99", "y"), ("abc", "y"), ("1", "n")])
def test_bad_input_writes_nothing(claims_dir: Path, answers: tuple[str, str]) -> None:
    assert run(claims_dir, *answers) == 1
    assert list((claims_dir / "dev").iterdir()) == []


def test_runs_the_validator_and_reports_the_todos(
    claims_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(claims_dir, "1", "y") == 0
    out = capsys.readouterr().out
    assert "written" in out and "validator:" in out and "error(s)" in out
