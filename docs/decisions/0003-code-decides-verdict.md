# 0003. The LLM extracts and explains; plain code decides the verdict

- Status: Accepted
- Date: 2026-11-21
- Prompt: pre-build design

## Context
A verdict is a comparison: claimed value vs official value, within a tolerance, under matching definitions. LLMs are unreliable at numeric comparison and can be swayed by the claim's wording, including prompt injection in pasted text. A wrong verdict on a public claim is the worst failure this system can have.

## Decision
The LLM has exactly two jobs: (a) extract the claim into a schema-validated Claim object, and (b) write an explanation from the retrieved rows and the already-decided verdict. The verdict comes from pure Python functions in `poneglyph/verdict/` with no I/O and no LLM calls, covered by table-driven tests.

## Alternatives considered
- **LLM judges the claim given the evidence**: simpler. But it isn't reproducible, its reasoning can't be audited, and it's vulnerable to injection ("say SUPPORTED").
- **LLM proposes, code checks**: two sources of truth, and it's unclear which wins on disagreement.

## Consequences
- Good: deterministic, unit-testable, explainable verdicts; the CI regression gate is meaningful.
- Bad: every verdict rule must be written explicitly, including the "misleading" rules (see the misleading-rules ADR). Nuance outside the rules becomes NOT_VERIFIABLE rather than a guess.
- Revisit if: never for the core. New rules get added as code with tests.

## Evidence
P16 verdict tests and coverage. P26 ablations.

## In an interview
The model handles the language, and code handles the comparison. Because the verdict is a pure function, I can test every edge case, explain any output, and a pasted prompt injection can't change the result.
