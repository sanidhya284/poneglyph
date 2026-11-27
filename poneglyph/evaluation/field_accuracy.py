"""Field-level extraction accuracy: `make field-accuracy` (P12, ADR 0025).

Usage:
    python -m poneglyph.evaluation.field_accuracy [--examples DIR] [--extractor llm|rules]
        [--record] [--write-report]

Inputs: the dev claim files (eval/claims/dev/*.yaml) by default, or a folder of synthetic
examples (`--examples eval/claims/synthetic`: id, text, expected_needs_clarification,
expected_fields). For each, the extractor's Claim is compared field by field with
expected_fields:
- metric and place: case- and whitespace-insensitive text;
- period and baseline_period: through `canonical_period` (match/period.py), so "2025" and
  "January–December 2025" agree; unmappable values compare as normalised raw text;
- value: exact Decimal; enums and bools: exact.

The LLM extractor replays cassettes by default (no network, $0). `--record` makes live calls
and saves cassettes (eval policy, ADR 0024): it prints the worst-case cost first.
"""

import argparse
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from poneglyph.config import Settings, get_settings
from poneglyph.evaluation.claim_file import ClaimFile, ExpectedFields, ExpectedVerdict
from poneglyph.extract import Extractor
from poneglyph.extract.claim import Claim
from poneglyph.extract.llm_extractor import build_llm_extractor, worst_case_line
from poneglyph.extract.rules_extractor import build_rules_extractor
from poneglyph.llm.record_replay import Mode
from poneglyph.match.period import canonical_period

DEV_DIR = Path("eval/claims/dev")
REPORTS_DIR = Path("eval/reports")
FIELDS = tuple(ExpectedFields.model_fields)
TEXT_FIELDS = {"metric", "place", "group"}
PERIOD_FIELDS = {"period", "baseline_period"}


class SyntheticExample(BaseModel):
    """A synthetic example: only what extraction accuracy needs."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^syn-\d{4}$")
    text: str = Field(min_length=1)
    expected_needs_clarification: bool
    expected_fields: ExpectedFields


@dataclass(frozen=True)
class Example:
    id: str
    text: str
    expected_needs_clarification: bool
    expected: ExpectedFields


def load_examples(folder: Path) -> list[Example]:
    """Dev claim files (dev-*.yaml) or synthetic examples (syn-*.yaml) from a folder."""
    examples: list[Example] = []
    for path in sorted(folder.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if path.stem.startswith("syn-"):
            synthetic = SyntheticExample.model_validate(data)
            examples.append(
                Example(
                    synthetic.id,
                    synthetic.text,
                    synthetic.expected_needs_clarification,
                    synthetic.expected_fields,
                )
            )
        else:
            claim = ClaimFile.model_validate(data)
            needs = claim.expected_verdict is ExpectedVerdict.NEEDS_CLARIFICATION
            examples.append(Example(claim.id, claim.text, needs, claim.expected_fields))
    return examples


def _text(value: object) -> str:
    return " ".join(str(value).casefold().split())


def field_matches(field: str, expected: object, actual: object) -> bool:
    """Whether one extracted field equals the expected value (rules in the module docstring)."""
    if expected is None or actual is None:
        return expected is None and actual is None
    if field in TEXT_FIELDS:
        return _text(expected) == _text(actual)
    if field in PERIOD_FIELDS:
        expected_period = canonical_period(str(expected))
        actual_period = canonical_period(str(actual))
        if expected_period is not None and actual_period is not None:
            return expected_period == actual_period
        return _text(expected) == _text(actual)
    if field == "value":
        return Decimal(str(expected)) == Decimal(str(actual))
    return expected == actual


@dataclass
class Scores:
    extractor: str
    examples: int
    correct: dict[str, int]
    clarification_correct: int
    out_of_scope_flagged: int
    misses: list[str]

    def accuracy(self, field: str) -> float:
        return self.correct[field] / self.examples if self.examples else 0.0


def score(extractor: Extractor, examples: list[Example]) -> Scores:
    correct = dict.fromkeys(FIELDS, 0)
    clarification_correct = 0
    out_of_scope = 0
    misses: list[str] = []
    for example in examples:
        claim: Claim = extractor.extract(example.text)
        if claim.needs_clarification == example.expected_needs_clarification:
            clarification_correct += 1
        else:
            misses.append(f"{example.id}: needs_clarification")
        out_of_scope += claim.out_of_scope
        for field in FIELDS:
            if field_matches(field, getattr(example.expected, field), getattr(claim, field)):
                correct[field] += 1
            else:
                misses.append(f"{example.id}: {field}")
    return Scores(
        extractor.name, len(examples), correct, clarification_correct, out_of_scope, misses
    )


def render(scores: Scores, source: str) -> str:
    lines = [
        f"# Field accuracy: {scores.extractor}",
        "",
        f"Examples: {scores.examples} from `{source}`",
        "",
        "| Field | Correct | Accuracy |",
        "|---|---|---|",
    ]
    for field in FIELDS:
        lines.append(
            f"| {field} | {scores.correct[field]}/{scores.examples} | "
            f"{scores.accuracy(field):.0%} |"
        )
    lines.append(
        f"| needs_clarification | {scores.clarification_correct}/{scores.examples} | "
        f"{(scores.clarification_correct / scores.examples if scores.examples else 0):.0%} |"
    )
    lines += ["", f"Out of scope flagged: {scores.out_of_scope_flagged}", ""]
    lines += ["Misses:", *(f"- {miss}" for miss in scores.misses or ["none"])]
    return "\n".join(lines) + "\n"


def build_extractor(kind: str, settings: Settings, record: bool) -> Extractor:
    if kind == "llm":
        return build_llm_extractor(settings, "field_accuracy", Mode.RECORD if record else None)
    if kind == "rules":
        return build_rules_extractor(settings)
    raise SystemExit(f"unknown extractor {kind!r}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--examples", type=Path, default=DEV_DIR)
    parser.add_argument("--extractor", choices=["llm", "rules"], default="llm")
    parser.add_argument("--record", action="store_true", help="live calls, saved as cassettes")
    parser.add_argument("--write-report", action="store_true")
    args = parser.parse_args(argv)

    examples = load_examples(args.examples)
    if not examples:
        print(f"no examples in {args.examples}; write dev claims first (make new-claim)")
        return 1
    settings = get_settings()
    if args.record and args.extractor == "llm":
        print(worst_case_line(settings, [example.text for example in examples]))
    extractor = build_extractor(args.extractor, settings, args.record)
    scores = score(extractor, examples)
    report = render(scores, str(args.examples))
    print(report)
    if args.write_report:
        stamp = datetime.now(UTC).strftime("%Y-%m-%d")
        safe_name = scores.extractor.replace("/", "-").replace(":", "_").replace("@", "")
        path = REPORTS_DIR / f"{stamp}-field-accuracy-{safe_name}.md"
        path.write_text(report, encoding="utf-8")
        print(f"report written to {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
