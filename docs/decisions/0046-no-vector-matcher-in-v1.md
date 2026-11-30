# 0046. v1 has no vector matcher (P15 dropped)

- Status: Accepted
- Date: 2026-11-30
- Prompt: phase A (v1 scope)
- Partly supersedes: ADR 0010 (the `metric_aliases` embedding column "deferred to P15")

## Context
P15 was to add a second matcher behind the same interface as the alias matcher (ADR 0027): an
embedding of each series' wording in a pgvector column on `metric_aliases`, for claims phrased
in ways the aliases don't cover. ADR 0010 left that column out until P15 chose an embedding
model; ADR 0027 and ADR 0031 name P15 as the thing to revisit if alias matching misses.

What the dev evaluation shows instead:
- With the LLM extractor and the alias matcher, the dev split is 22/22 verdicts and 16/16
  citations (`eval/reports/2026-11-27-eval-dev-llm-cloudflare.md`). None of the three misses
  found along the way was a matching miss: a missing claim field (ADR 0041), a model flag the
  code now ignores (ADR 0042) and a scoring rule (ADR 0043).
- The rules baseline's 4 misses on dev are extraction misses, not matching misses
  (`eval/reports/2026-11-30-extractors-dev.md`).
- Metric wording is normalised before matching, with plural handling and user-approved
  synonyms (ADR 0027, ADR 0028).

## Decision
No vector matcher in v1. Matching stays the alias matcher plus approved synonyms. pgvector
stays installed (the extension is already created), so adding the column later is still a
pure `ADD COLUMN` (ADR 0010, rule 7).

## Alternatives considered
- **Build P15 now:** an embedding model to choose and host, an extra model call per claim
  (neurons against the shared daily cap, ADR 0034), a similarity threshold to tune, and a
  second source of matches to explain, all without a measured miss to fix.
- **Wait for the held-out and blind results before deciding:** the decision is cheap to reverse
  (additive column, same interface), so v1 doesn't need to wait.

## Consequences
- Good: one matcher, deterministic and explainable: a match is an alias or an approved synonym,
  and every one is in the database with its origin.
- Bad / accepted cost: wording the aliases don't cover ("jobless rate" if it isn't an alias)
  gets NOT_VERIFIABLE (`metric_not_matched`) instead of a fuzzy match. The fix is a reviewed
  synonym (ADR 0028), not a model.
- Revisit if: the held-out test set or the friend's blind claims show `metric_not_matched` on
  claims whose metric is stored, more than a synonym can fix.

## Evidence
`eval/reports/2026-11-27-eval-dev-llm-cloudflare.md`, `eval/reports/2026-11-30-extractors-dev.md`.
The dev split is the tuning set; the independent check is still to come.

## In an interview
I planned an embedding matcher, then measured before building it: every miss on the dev set was
extraction or scoring, none was matching. So v1 keeps the matcher you can audit line by line,
and the vector column stays one additive migration away.
