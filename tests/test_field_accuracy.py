"""Field-accuracy script (P12): comparison rules, example loading and scoring."""

from decimal import Decimal
from pathlib import Path

import pytest

from poneglyph.config import Settings
from poneglyph.evaluation.field_accuracy import (
    FIELDS,
    field_matches,
    load_examples,
    render,
    score,
)
from poneglyph.extract.claim import Claim
from poneglyph.extract.llm_extractor import LLMExtractor
from poneglyph.llm.record_replay import CASSETTE_DIR, Mode, RecordReplay
from tests.conftest import REPO_ROOT

SYNTHETIC = REPO_ROOT / "eval/claims/synthetic"


@pytest.mark.parametrize(
    ("field", "expected", "actual", "same"),
    [
        ("period", "2025", "January–December 2025", True),
        ("period", "2025 calendar year", "PLFS 2025", True),
        ("baseline_period", "2023-24", "July 2023–June 2024", True),
        ("period", "2025", "2024", False),
        ("period", "last year", "Last  Year", True),  # unmappable: normalised raw text
        ("period", "last year", "2025", False),
        ("metric", "Unemployment Rate", "unemployment  rate", True),
        ("place", "Kerala", "kerala state", False),
        ("value", "7", Decimal("7.0"), True),
        ("value", "7", Decimal("7.1"), False),
        ("approximate", True, False, False),
        ("sex", None, None, True),
        ("sex", None, "female", False),
    ],
)
def test_field_matches(field: str, expected: object, actual: object, same: bool) -> None:
    assert field_matches(field, expected, actual) is same


def test_synthetic_examples_load() -> None:
    examples = load_examples(SYNTHETIC)
    assert [e.id for e in examples] == ["syn-0001", "syn-0002", "syn-0003"]
    assert [e.expected_needs_clarification for e in examples] == [False, False, True]


class EchoExtractor:
    """Returns the expected fields exactly, so every field scores."""

    def __init__(self, answers: dict[str, Claim]) -> None:
        self.answers = answers

    @property
    def name(self) -> str:
        return "echo"

    def extract(self, text: str) -> Claim:
        return self.answers[text]


def test_a_perfect_extractor_scores_every_field() -> None:
    examples = load_examples(SYNTHETIC)
    answers = {}
    for example in examples:
        reason = "missing_metric" if example.expected_needs_clarification else None
        answers[example.text] = Claim.model_validate(
            {
                **example.expected.model_dump(),
                "needs_clarification": example.expected_needs_clarification,
                "clarification_reason": reason,
            }
        )
    scores = score(EchoExtractor(answers), examples)
    assert all(scores.correct[field] == 3 for field in FIELDS)
    assert scores.clarification_correct == 3 and scores.misses == []
    assert "| value | 3/3 | 100% |" in render(scores, "synthetic")


def test_llm_extractor_replays_the_synthetic_examples() -> None:
    """The 3 synthetic examples were recorded once on Ollama; scoring replays them offline."""
    defaults = Settings.model_fields
    llm = RecordReplay("ollama", "llama3.2:3b", Mode.REPLAY, cassette_dir=REPO_ROOT / CASSETTE_DIR)
    extractor = LLMExtractor(
        llm, defaults["extract_max_tokens"].default, defaults["max_claim_chars"].default
    )
    scores = score(extractor, load_examples(SYNTHETIC))
    assert scores.examples == 3


def test_empty_folder_is_reported(tmp_path: Path) -> None:
    assert load_examples(tmp_path) == []
