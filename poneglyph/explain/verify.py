"""Checks on an explanation's numbers (rule 3, ADR 0004). A failure of either means the
explanation is discarded and the template is used instead (explain/writer.py).

- verify_numbers: every number must be in the evidence. Numbers are compared as numbers
  (17 == 17.0, 1,000 == 1000; see explain/numbers.py).
- verify_units: a difference derived by code is in percentage points, so it must not be called
  "percent" or "%". A number that also equals a non-derived evidence number (a published value,
  the claimed value, an age bound...) is left alone, since the text may mean that number.
"""

import re
from dataclasses import dataclass
from decimal import Decimal

from poneglyph.explain.evidence import Evidence
from poneglyph.explain.numbers import extract_numbers, number_spans

# Right after a number: "%", "percent" or "per cent" -- but not "percentage point(s)".
_PERCENT_AFTER = re.compile(r"\s*(?:%|per\s*cent(?!age))", re.IGNORECASE)


@dataclass(frozen=True)
class VerifyResult:
    ok: bool
    unknown: tuple[Decimal, ...]  # numbers in the text that aren't in the evidence


def verify_numbers(text: str, evidence: Evidence) -> VerifyResult:
    unknown = tuple(n for n in extract_numbers(text) if not evidence.allows(n))
    return VerifyResult(ok=not unknown, unknown=unknown)


def verify_units(text: str, evidence: Evidence) -> VerifyResult:
    """Fails for each derived difference that the text gives in percent."""
    wrong = tuple(
        number
        for number, end in number_spans(text)
        if evidence.only_derived(number) and _PERCENT_AFTER.match(text, end)
    )
    return VerifyResult(ok=not wrong, unknown=wrong)
