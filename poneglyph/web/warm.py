"""`poneglyph warm-examples`: run the page's examples through /check's pipeline so they're
cached, and check each verdict against the spec-checked expectation (ADR 0040).

Before any call it prints the worst-case cost, as every live run does (ADR 0024). Each example
runs in its own transaction, exactly as POST /check would (cache lookup first, so a warm cache
costs nothing). An example whose verdict differs from its expected verdict is a FAIL: it must be
removed from poneglyph/web/examples.py or replaced, never kept on the page.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from sqlalchemy.orm import Session, sessionmaker

from poneglyph.explain.writer import EXPLAIN_SYSTEM_PROMPT
from poneglyph.extract.llm_extractor import worst_case_line
from poneglyph.llm.budget import estimate_max_neurons
from poneglyph.pipeline import Pipeline, run_check
from poneglyph.web.examples import Example

# A generous upper bound on one explanation call's input (as in `poneglyph check --record`).
EXPLAIN_INPUT_CHARS_WORST_CASE = 4_000


@dataclass(frozen=True)
class WarmResult:
    example: Example
    verdict: str
    cached: bool

    @property
    def passed(self) -> bool:
        return self.verdict == self.example.expected_verdict


def cost_lines(pipeline: Pipeline, examples: Sequence[Example]) -> list[str]:
    """The worst case, said before any call (cached examples will cost nothing)."""
    settings = pipeline.settings
    lines = [worst_case_line(settings, [example.text for example in examples])]
    explain = estimate_max_neurons(
        settings.llm_provider,
        settings.llm_model,
        len(EXPLAIN_SYSTEM_PROMPT) + EXPLAIN_INPUT_CHARS_WORST_CASE,
        settings.explain_max_tokens,
    )
    line = f"plus at most {len(examples)} explanation call(s)"
    if explain is not None:
        line += f": up to {explain * len(examples):,.0f} neurons"
    lines.append(line + ". Examples already cached cost nothing.")
    return lines


def warm_examples(
    sessions: sessionmaker[Session],
    pipeline: Pipeline,
    examples: Sequence[Example],
    echo: Callable[[str], None],
) -> list[WarmResult]:
    """Print the cost, then check each example; one PASS/FAIL line per example."""
    for line in cost_lines(pipeline, examples):
        echo(line)
    results: list[WarmResult] = []
    for example in examples:
        with sessions.begin() as session:
            response = run_check(session, example.text, pipeline)
        result = WarmResult(example, response.verdict, response.cached)
        results.append(result)
        status = "PASS" if result.passed else "FAIL"
        echo(
            f"{status}  {example.eval_claim}  expected {example.expected_verdict}, "
            f"got {response.verdict}  cached={response.cached}  {example.text}"
        )
    passed = sum(result.passed for result in results)
    echo(f"{passed}/{len(results)} PASS, {sum(r.cached for r in results)} cached")
    return results
