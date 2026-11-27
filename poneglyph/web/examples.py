"""The one-click examples on the public page (ADR 0040).

Each is a synthetic sentence (made up for testing, not anyone's real claim) on a fact the
synthetic eval set already checks against the spec: the same place, number and expected verdict
as the eval claim named in `eval_claim`, without its "Synthetic test claim:" prefix.
`poneglyph warm-examples` runs them on the server so they're cached, and checks each verdict.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Example:
    text: str
    expected_verdict: str
    eval_claim: str  # the eval/claims/synthetic-eval file with the same fact and verdict


EXAMPLES: tuple[Example, ...] = (
    Example("Bihar's unemployment rate was 3.8% in 2025.", "SUPPORTED", "syn-0001"),
    Example("The unemployment rate in Mizoram was 9.5% in 2025.", "CONTRADICTED", "syn-0002"),
    Example(
        "Bihar's unemployment rate was 12.1% in 2025.", "MISLEADING_WITHOUT_CONTEXT", "syn-0005"
    ),
    Example("Bihar had 3 crore unemployed people in 2025.", "NOT_VERIFIABLE", "syn-0004"),
)
