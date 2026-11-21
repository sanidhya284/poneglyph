# 0004. Every number in an explanation must appear in the evidence

- Status: Accepted
- Date: 2026-11-21
- Prompt: pre-build design (implemented in P17)

## Context
Even with the verdict decided in code, the LLM writes the explanation text and could hallucinate a figure. That would put a made-up number next to an official citation.

## Decision
`verify_numbers(text, rows)` extracts every number from the explanation and checks each one appears in the evidence rows, allowing formatting differences (5.1 vs 5.10, 1,000 vs 1000). On any failure, discard the LLM text, use a templated explanation, and log the event.

## Alternatives considered
- **Trust the prompt ("only use these numbers")**: instructions reduce but don't eliminate hallucinations.
- **Templated explanations only**: always safe but reads poorly. Kept as the fallback.

## Consequences
- Good: a hard guarantee checked in code, not a hope.
- Bad: legitimate derived numbers (e.g. a computed difference) fail the check unless also added to the evidence. Decision: computed values are added to the evidence object explicitly by code.
- Revisit if: fallback rate is high enough to hurt readability (measure in eval reports).

## Evidence
Fallback rate per eval run (to be reported from P18 onward).

## In an interview
I don't ask the model to be honest, I check it. Any number the model writes has to appear in the evidence rows, or the explanation is thrown away and replaced with a template.
