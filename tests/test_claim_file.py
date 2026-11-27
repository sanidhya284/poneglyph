"""Tests for the eval claim-file model and `make validate-claims` (poneglyph/evaluation)."""

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from poneglyph.evaluation.claim_file import ClaimFile, EvidenceRef, ExpectedFields
from poneglyph.evaluation.validate import main, validate_claims_dir

REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATES_DIR = REPO_ROOT / "eval" / "claims" / "templates"
MANIFEST_SOURCE = "data/raw/plfs/plfs_2025_annual_ur.json"


def evidence_row(**overrides: Any) -> dict[str, Any]:
    """One expected evidence row (placeholders). Defaults agree with valid_claim()."""
    row: dict[str, Any] = {
        "source": MANIFEST_SOURCE,
        "report_table": "18.0",
        "report_page": 154,
        "place": "Placeholder State",
        "period": "placeholder period",
        "sex": "person",
        "sector": "rural_urban",
        "activity_measure": "ps_ss",
        "age_group": "15_plus",
        "breakdown": None,
    }
    row.update(overrides)
    return row


def valid_claim(claim_id: str = "dev-0001") -> dict[str, Any]:
    """A minimal valid claim. Values are placeholders, not real statistics."""
    return {
        "id": claim_id,
        "text": "Placeholder claim text.",
        "expected_verdict": "SUPPORTED",
        "expected_fields": {
            "metric": "unemployment_rate",
            "place": "Placeholder State",
            "period": "placeholder period",
            "baseline_period": None,
            "comparison": "equals",
            "value": "1.0",
            "unit": "percent",
            "approximate": False,
            "sex": None,
            "sector": None,
            "activity_measure": "ps_ss",
            "age_group": "15_plus",
            "out_of_scope": False,
        },
        "expected_evidence": [evidence_row()],
        "expected_misleading_rule": None,
        "tags": [],
        "phrasing": "human",
        "author": "test",
        "notes": None,
    }


def make_tree(tmp_path: Path, claims: dict[str, str]) -> Path:
    """Create eval/claims/dev/<name> files and a manifest; return the claims dir."""
    claims_dir = tmp_path / "eval" / "claims"
    (claims_dir / "dev").mkdir(parents=True)
    for name, content in claims.items():
        (claims_dir / "dev" / name).write_text(content, encoding="utf-8")
    manifest = tmp_path / "data" / "raw" / "manifest.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps([{"path": MANIFEST_SOURCE}]), encoding="utf-8")
    return claims_dir


def errors_for(
    tmp_path: Path, claim: dict[str, Any], file_name: str = "dev-0001.yaml"
) -> list[str]:
    claims_dir = make_tree(tmp_path, {file_name: yaml.safe_dump(claim, sort_keys=False)})
    _, errors = validate_claims_dir(claims_dir, tmp_path / "data" / "raw" / "manifest.json")
    return errors


def test_valid_claim_passes(tmp_path: Path) -> None:
    assert errors_for(tmp_path, valid_claim()) == []


def test_value_is_parsed_as_decimal_from_quoted_string(tmp_path: Path) -> None:
    claim = ClaimFile.model_validate(valid_claim())
    assert str(claim.expected_fields.value) == "1.0"


@pytest.mark.parametrize(
    ("change", "expected_message"),
    [
        (lambda c: c.update(unexpected_key="x"), "unexpected_key"),
        (lambda c: c["expected_fields"].update(value=1.5), "quoted string"),
        (lambda c: c["expected_fields"].update(sector="suburban"), "sector"),
        (lambda c: c.update(tags=["not_a_tag"]), "tags"),
        (lambda c: c.update(text="x" * 501), "text"),
        (lambda c: c.update(text=""), "text"),
        (lambda c: c.update(expected_evidence=[]), "expected_evidence"),
        (
            lambda c: c.update(expected_verdict="MISLEADING_WITHOUT_CONTEXT"),
            "expected_misleading_rule",
        ),
        (lambda c: c.update(expected_misleading_rule="M4_sector"), "expected_misleading_rule"),
        (lambda c: c.update(expected_verdict="NOT_VERIFIABLE"), "expected_evidence"),
        (lambda c: c.update(tags=["out_of_scope"]), "out_of_scope"),
        (lambda c: c["expected_fields"].update(comparison=None), "comparison"),
        (lambda c: c["expected_fields"].update(period=2025), "period"),
        (lambda c: c.update(id="claim-1"), "id"),
        (lambda c: c["expected_fields"].update(unit="%"), "unit"),
        (lambda c: c["expected_fields"].pop("approximate"), "approximate"),
        (lambda c: c["expected_fields"].update(out_of_scope=True), "out_of_scope"),
        (lambda c: c.pop("phrasing"), "phrasing"),
        (lambda c: c.update(phrasing="ai"), "phrasing"),
        (lambda c: c.update(constructed="chatgpt"), "constructed"),
    ],
)
def test_invalid_claims_fail(tmp_path: Path, change: Any, expected_message: str) -> None:
    claim = valid_claim()
    change(claim)

    errors = errors_for(tmp_path, claim)

    assert errors, "expected a validation error"
    assert any(expected_message in e for e in errors), errors


def misleading_sector_claim() -> dict[str, Any]:
    """States sector=urban; the number matches the rural + urban row (rule M4)."""
    claim = valid_claim()
    claim["expected_verdict"] = "MISLEADING_WITHOUT_CONTEXT"
    claim["expected_misleading_rule"] = "M4_sector"
    claim["tags"] = ["sector_mismatch"]
    claim["expected_fields"]["sector"] = "urban"
    claim["expected_evidence"] = [
        evidence_row(sector="urban"),  # framing row
        evidence_row(sector="rural_urban"),  # row the number matches
    ]
    return claim


def test_misleading_with_rule_passes(tmp_path: Path) -> None:
    assert errors_for(tmp_path, misleading_sector_claim()) == []


def test_sector_rule_fires_on_defaulted_sector(tmp_path: Path) -> None:
    """ADR 0017: unstated sector = rural + urban; an urban number is MISLEADING via M4."""
    claim = misleading_sector_claim()
    claim["expected_fields"]["sector"] = None
    claim["expected_evidence"] = [
        evidence_row(sector="rural_urban"),  # framing row at the headline default
        evidence_row(sector="urban"),
    ]

    assert errors_for(tmp_path, claim) == []


def test_youth_figure_quoted_as_the_rate_is_misleading_via_m3(tmp_path: Path) -> None:
    """ADR 0017's natural M3 pattern: no age stated, number is the 15-29 figure."""
    claim = valid_claim()
    claim["expected_verdict"] = "MISLEADING_WITHOUT_CONTEXT"
    claim["expected_misleading_rule"] = "M3_age_group"
    claim["tags"] = ["age_group_mismatch"]
    claim["expected_fields"]["age_group"] = None
    claim["expected_fields"]["activity_measure"] = None
    claim["expected_evidence"] = [
        evidence_row(age_group="all_ages"),  # framing: headline default
        evidence_row(age_group="15-29"),
    ]

    assert errors_for(tmp_path, claim) == []


def test_activity_measure_rule_needs_the_measure_stated(tmp_path: Path) -> None:
    """ADR 0017: an unstated activity measure is searched, so M2 can't fire on it."""
    claim = valid_claim()
    claim["expected_verdict"] = "MISLEADING_WITHOUT_CONTEXT"
    claim["expected_misleading_rule"] = "M2_activity_measure"
    claim["tags"] = ["activity_measure_mismatch"]
    claim["expected_fields"]["activity_measure"] = None
    claim["expected_evidence"] = [
        evidence_row(activity_measure="ps_ss"),
        evidence_row(activity_measure="cws"),
    ]

    errors = errors_for(tmp_path, claim)

    assert any("only fires when the claim states activity_measure" in e for e in errors), errors


def test_dimension_rule_needs_framing_and_matched_rows(tmp_path: Path) -> None:
    claim = misleading_sector_claim()
    claim["expected_evidence"] = [evidence_row(sector="urban")]

    errors = errors_for(tmp_path, claim)

    assert any("framing row and the matched row" in e for e in errors), errors


def test_dimension_rule_matched_row_must_differ_on_that_dimension(tmp_path: Path) -> None:
    claim = misleading_sector_claim()
    claim["expected_evidence"][1]["sector"] = "urban"

    errors = errors_for(tmp_path, claim)

    assert any("must differ from the claim on sector" in e for e in errors), errors


@pytest.mark.parametrize("rule", ["M6b_state_as_national"])
def test_rules_disabled_in_v1_are_rejected(tmp_path: Path, rule: str) -> None:
    claim = misleading_sector_claim()
    claim["expected_misleading_rule"] = rule

    errors = errors_for(tmp_path, claim)

    assert any("disabled in v1" in e for e in errors), errors


def test_age_group_rule_is_enabled_again(tmp_path: Path) -> None:
    """ADR 0016 re-enabled M3: youth rate stated, number is the all-ages figure."""
    claim = valid_claim()
    claim["expected_verdict"] = "MISLEADING_WITHOUT_CONTEXT"
    claim["expected_misleading_rule"] = "M3_age_group"
    claim["tags"] = ["age_group_mismatch"]
    claim["expected_fields"]["age_group"] = "15-29"
    claim["expected_evidence"] = [
        evidence_row(age_group="15-29"),
        evidence_row(age_group="all_ages"),
    ]

    assert errors_for(tmp_path, claim) == []


def test_design_change_rule_needs_baseline_period(tmp_path: Path) -> None:
    claim = misleading_sector_claim()
    claim["expected_misleading_rule"] = "M1_design_change"

    errors = errors_for(tmp_path, claim)

    assert any("baseline_period" in e for e in errors), errors


def test_supported_evidence_must_agree_with_stated_dimensions(tmp_path: Path) -> None:
    claim = valid_claim()
    claim["expected_fields"]["sex"] = "female"  # stated; evidence row says person

    errors = errors_for(tmp_path, claim)

    assert any("disagrees with the claim's stated sex" in e for e in errors), errors


def test_supported_unstated_sector_must_be_the_default(tmp_path: Path) -> None:
    """ADR 0017: unstated sex/sector/age mean the headline default, not a search."""
    claim = valid_claim()  # sex and sector unstated
    claim["expected_evidence"] = [evidence_row(sector="urban")]

    errors = errors_for(tmp_path, claim)

    assert any("headline default" in e for e in errors), errors


def test_supported_unstated_measure_may_match_cws(tmp_path: Path) -> None:
    """ADR 0017: only the activity measure is searched (ps+ss, then CWS)."""
    claim = valid_claim()
    claim["expected_fields"]["activity_measure"] = None
    claim["expected_evidence"] = [evidence_row(activity_measure="cws")]

    assert errors_for(tmp_path, claim) == []


def test_contradicted_framing_row_uses_headline_default_for_unstated(tmp_path: Path) -> None:
    claim = valid_claim()
    claim["expected_verdict"] = "CONTRADICTED"
    claim["expected_evidence"] = [evidence_row(sector="urban")]  # sector unstated

    errors = errors_for(tmp_path, claim)

    assert any("headline default" in e for e in errors), errors


def test_ambiguous_tag_goes_with_needs_clarification(tmp_path: Path) -> None:
    claim = valid_claim()
    claim["expected_verdict"] = "NEEDS_CLARIFICATION"
    claim["expected_evidence"] = []
    assert errors_for(tmp_path, claim) != []  # NEEDS_CLARIFICATION without the tag

    claim["tags"] = ["ambiguous"]
    assert errors_for(tmp_path / "ok", claim) == []


def test_supported_unstated_age_may_match_15_plus(tmp_path: Path) -> None:
    """ADR 0018: the press release headlines 15+, so an unstated age accepts it too."""
    claim = valid_claim()
    claim["expected_fields"]["age_group"] = None
    claim["expected_evidence"] = [evidence_row(age_group="15_plus")]

    assert errors_for(tmp_path, claim) == []


def test_m3_cannot_target_an_accepted_age_when_age_is_unstated(tmp_path: Path) -> None:
    """ADR 0018: 15+ quoted without an age is SUPPORTED, not MISLEADING."""
    claim = valid_claim()
    claim["expected_verdict"] = "MISLEADING_WITHOUT_CONTEXT"
    claim["expected_misleading_rule"] = "M3_age_group"
    claim["tags"] = ["age_group_mismatch"]
    claim["expected_fields"]["age_group"] = None
    claim["expected_evidence"] = [
        evidence_row(age_group="all_ages"),
        evidence_row(age_group="15_plus"),
    ]

    errors = errors_for(tmp_path, claim)

    assert any("accepted for an unstated age group" in e for e in errors), errors


def test_supported_with_unstated_age_cannot_match_another_age(tmp_path: Path) -> None:
    """ADR 0017 replaced ADR 0016's search: this is now MISLEADING (M3), not SUPPORTED."""
    claim = valid_claim()
    claim["expected_fields"]["age_group"] = None
    claim["expected_evidence"] = [evidence_row(age_group="15-29")]

    errors = errors_for(tmp_path, claim)

    assert any("headline default" in e for e in errors), errors


def test_not_verifiable_without_evidence_passes(tmp_path: Path) -> None:
    claim = valid_claim()
    claim["expected_verdict"] = "NOT_VERIFIABLE"
    claim["expected_evidence"] = []

    assert errors_for(tmp_path, claim) == []


def test_evidence_source_must_be_in_manifest(tmp_path: Path) -> None:
    claim = valid_claim()
    claim["expected_evidence"][0]["source"] = "data/raw/plfs/not_downloaded.json"

    errors = errors_for(tmp_path, claim)

    assert any("not in data/raw/manifest.json" in e for e in errors), errors


def test_id_must_match_file_name(tmp_path: Path) -> None:
    errors = errors_for(tmp_path, valid_claim("dev-0002"), file_name="dev-0001.yaml")

    assert any("does not match file name" in e for e in errors), errors


def test_duplicate_ids_are_reported(tmp_path: Path) -> None:
    claim = yaml.safe_dump(valid_claim("dev-0001"), sort_keys=False)
    claims_dir = make_tree(tmp_path, {"dev-0001.yaml": claim, "dev-0001.yml": claim})

    _, errors = validate_claims_dir(claims_dir, tmp_path / "data" / "raw" / "manifest.json")

    assert any("duplicate id" in e for e in errors), errors


def test_cli_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good = make_tree(tmp_path / "good", {"dev-0001.yaml": yaml.safe_dump(valid_claim())})
    manifest = tmp_path / "good" / "data" / "raw" / "manifest.json"
    assert main([str(good), "--manifest", str(manifest)]) == 0
    assert "1 claim file(s) checked, 0 error(s)" in capsys.readouterr().out

    bad_claim = valid_claim()
    bad_claim["expected_verdict"] = "PROBABLY_TRUE"
    bad = make_tree(tmp_path / "bad", {"dev-0001.yaml": yaml.safe_dump(bad_claim)})
    manifest = tmp_path / "bad" / "data" / "raw" / "manifest.json"
    assert main([str(bad), "--manifest", str(manifest)]) == 1


def test_empty_dev_dir_is_valid(tmp_path: Path) -> None:
    claims_dir = make_tree(tmp_path, {})

    count, errors = validate_claims_dir(claims_dir, tmp_path / "data" / "raw" / "manifest.json")

    assert (count, errors) == (0, [])


def keys_of(model: type[ClaimFile] | type[ExpectedFields] | type[EvidenceRef]) -> set[str]:
    return set(model.model_fields)


@pytest.mark.parametrize(
    "template",
    sorted(TEMPLATES_DIR.glob("*.yaml")),
    ids=lambda p: p.name,
)
def test_templates_have_exactly_the_model_fields(template: Path) -> None:
    data = yaml.safe_load(template.read_text(encoding="utf-8"))

    assert set(data) == keys_of(ClaimFile)
    assert set(data["expected_fields"]) == keys_of(ExpectedFields)
    for item in data["expected_evidence"]:
        assert set(item) == keys_of(EvidenceRef)


def test_there_are_three_templates() -> None:
    assert len(sorted(TEMPLATES_DIR.glob("*.yaml"))) == 3


def test_out_of_scope_claim_passes(tmp_path: Path) -> None:
    claim = valid_claim()
    claim["expected_verdict"] = "OUT_OF_SCOPE"
    claim["expected_evidence"] = []
    claim["tags"] = ["out_of_scope"]
    claim["expected_fields"].update(out_of_scope=True, value=None, comparison=None, unit=None)
    assert errors_for(tmp_path, claim) == []


def test_a_free_text_field_left_as_todo_is_an_error(tmp_path: Path) -> None:
    """ "TODO" is a valid string, so the model alone would accept it in text or place."""
    claim = valid_claim()
    claim["text"] = "TODO"
    claim["expected_fields"]["place"] = "TODO"
    claim["expected_evidence"][0]["source"] = "TODO"
    errors = errors_for(tmp_path, claim)
    for location in ("text", "expected_fields.place", "expected_evidence.0.source"):
        assert any(location in e and "still TODO" in e for e in errors), errors


def test_id_prefix_must_match_the_folder(tmp_path: Path) -> None:
    claim = valid_claim("syn-0001")
    errors = errors_for(tmp_path, claim, "syn-0001.yaml")  # written into dev/
    assert any("must start with 'dev-'" in e for e in errors), errors


def test_smoke_list_ids_must_be_existing_dev_claims(tmp_path: Path) -> None:
    from poneglyph.evaluation.validate import smoke_list_errors

    (tmp_path / "dev").mkdir()
    (tmp_path / "dev" / "dev-0001.yaml").write_text("x", encoding="utf-8")
    (tmp_path / "smoke.txt").write_text(
        "# comment\ndev-0001\ndev-0002\ntest-0001\ndev-0001\n", encoding="utf-8"
    )
    errors = smoke_list_errors(tmp_path)
    assert any("'dev-0002' has no file" in e for e in errors)
    assert any("'test-0001' is not a dev claim id" in e for e in errors)
    assert any("duplicate id 'dev-0001'" in e for e in errors)
    assert len(errors) == 3


def test_smoke_claims_may_only_cite_fixture_places(tmp_path: Path) -> None:
    """CI replays the smoke set on the committed fixtures (P20), so every place a smoke claim
    cites must be in them."""
    import json

    from poneglyph.evaluation.validate import smoke_place_errors

    (tmp_path / "dev").mkdir()
    inside = valid_claim("dev-0001")
    outside = valid_claim("dev-0002")
    outside["expected_evidence"][0]["place"] = "Kerala"
    for claim in (inside, outside):
        (tmp_path / "dev" / f"{claim['id']}.yaml").write_text(yaml.safe_dump(claim), "utf-8")
    fixture = tmp_path / "ur.json"
    states = {inside["expected_evidence"][0]["place"], "All India"}
    fixture.write_text(json.dumps({"data": [{"state": s} for s in states]}), "utf-8")

    (tmp_path / "smoke.txt").write_text("dev-0001\n", encoding="utf-8")
    assert smoke_place_errors(tmp_path, fixture) == []
    (tmp_path / "smoke.txt").write_text("dev-0001\ndev-0002\n", encoding="utf-8")
    [error] = smoke_place_errors(tmp_path, fixture)
    assert "'dev-0002' cites 'Kerala'" in error and "make_test_fixtures.py" in error


@pytest.mark.parametrize("constructed", ["worksheet", "hand_written", "friend_written", None])
def test_constructed_says_how_the_claim_was_made(tmp_path: Path, constructed: str | None) -> None:
    """Optional, so earlier files stay valid; reports can split worksheet-built claims from
    hand-written and friend-written ones."""
    claim = valid_claim()
    if constructed is not None:
        claim["constructed"] = constructed
    assert errors_for(tmp_path, claim, f"{claim['id']}.yaml") == []


def test_expected_group_is_optional_and_defaults_to_none() -> None:
    # ADR 0041: files written before the field existed stay valid ("states no group").
    claim = valid_claim()
    assert "group" not in claim["expected_fields"]
    assert ClaimFile.model_validate(claim).expected_fields.group is None
    claim["expected_fields"]["group"] = "Scheduled Tribes"
    assert ClaimFile.model_validate(claim).expected_fields.group == "Scheduled Tribes"
