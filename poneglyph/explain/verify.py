"""verify_numbers (rule 3, ADR 0004): every number in an explanation must be in the evidence.

Numbers are compared as numbers (17 == 17.0, 1,000 == 1000; see explain/numbers.py). A failure
means the explanation is discarded and the template is used instead (explain/writer.py).
"""

from dataclasses import dataclass
from decimal import Decimal

from poneglyph.explain.evidence import Evidence
from poneglyph.explain.numbers import extract_numbers


@dataclass(frozen=True)
class VerifyResult:
    ok: bool
    unknown: tuple[Decimal, ...]  # numbers in the text that aren't in the evidence


def verify_numbers(text: str, evidence: Evidence) -> VerifyResult:
    unknown = tuple(n for n in extract_numbers(text) if not evidence.allows(n))
    return VerifyResult(ok=not unknown, unknown=unknown)
