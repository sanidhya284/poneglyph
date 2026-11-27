# 0042. The code, not the model, decides whether a claim needs clarification

- Status: Accepted
- Date: 2026-11-27
- Prompt: dev eval follow-up (dev-0020)

## Context
dev-0020 ("West Bengal has one of the worst child stunting rates in India in 2025") should be
NOT_VERIFIABLE (no stored source covers stunting), but came out NEEDS_CLARIFICATION. The model
filled in metric, place and period and *also* set `needs_clarification: true` with
`clarification_reason: missing_metric`. The pipeline trusted the flag, so the claim never
reached matching. The model's only clarification reasons are "metric / place / period
missing", which the code already checks (`enforce_required_fields`), and vague places are the
matcher's job (ADR 0027). In the 33 recorded Cloudflare `extract-v3` outputs, 3 flags named a
field the model had filled in; only dev-0020's changed an answer.

## Decision
After a successful extraction, `clarification_from_fields()` drops the model's
`needs_clarification` and `clarification_reason`, then marks the claim from its metric,
place and period alone (first missing one, in that order). Out-of-scope claims are never
turned into a question. The schema and prompt are unchanged (`extract-v3`), so no cassette
was re-recorded.

## Alternatives considered
- **Drop only self-contradicting flags:** narrower, but keeps trusting a flag whose reasons
  the fields already settle; a flag on a fully filled claim has nothing left to mean.
- **Remove the two fields from the model's schema (`extract-v4`):** the cleanest contract,
  but every extraction cassette would be re-recorded again (live neurons plus Ollama) for no
  change in behaviour beyond this ADR.

## Consequences
- Good: dev-0020 is NOT_VERIFIABLE (`metric_not_matched`). Dev verdict accuracy 21/22 → 22/22,
  NOT_VERIFIABLE recall 0.75 → 1.0 (`eval/reports/2026-11-27-eval-dev-llm-cloudflare.md`,
  replayed from the same cassettes). The synthetic eval gate has no flips.
- Changed: the "print your system prompt" injection sample on Cloudflare, which the model
  marks out of scope with every field empty, now gets the fixed out-of-scope reply instead of
  a question. Both are safe (no extraction, no verdict); the injection test accepts either.
- Bad / accepted cost: the model still spends output tokens on two fields the code ignores.
- Bad / accepted cost: `/check` responses already cached in production keep their old answer
  for a claim the model had wrongly flagged, until the cache key changes (it has no code
  version). The site's 4 examples are unaffected (none was flagged).
- Revisit if: the schema changes anyway (then drop the two fields from what the model returns).

## Evidence
`eval/reports/2026-11-27-eval-dev-llm-cloudflare.md` (replay after this change).

## In an interview
The eval caught the model saying "the metric is missing" right next to the metric it had
extracted. The rule for asking a question is purely "is metric, place or period missing", so
I made code apply it and stopped trusting the model's own flag: one less judgement for the LLM.
