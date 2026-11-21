# 0006. Evaluation: hand-labelled claims, locked test set, blind claims, replayed CI gate

- Status: Accepted
- Date: 2026-11-21
- Prompt: pre-build design (implemented P05, P18-P20, P27)

## Context
The project's credibility rests on measured results. Risks are: tuning on the test set, labelling bias (I write both the system and the claims), non-deterministic LLM output making CI flaky, and paying for API calls on every PR.

## Decision
- 60+ hand-written labelled claims, mix about 40% supported, 25% contradicted, 15% misleading, 20% not verifiable, including tricky cases (rounding, outdated figures, unit mix-ups, state vs national, definition mismatch).
- Dev/test split. Test files are hashed and locked; CI fails if they change. The test split runs once for final numbers.
- A friend writes 10 claims blind from the source files.
- The claim set is published.
- Metrics: verdict accuracy, per-class precision/recall with raw counts, NOT_VERIFIABLE recall, extraction field accuracy, citation correctness, latency p50/p95, cost per claim.
- CI runs a 20-claim smoke set on every PR using recorded LLM responses (free, deterministic) and fails on regression. Full live runs are manual or nightly.

## Alternatives considered
- **No held-out set**: numbers would be overfit to my own tuning.
- **LLM-generated claims**: cheap but inherits the model's blind spots and my prompt's bias.
- **Live LLM in CI**: costs money and is flaky.

## Consequences
- Good: numbers I can defend; regressions are caught automatically.
- Bad: small per-class counts (only a few MISLEADING claims in test), so results are reported with raw counts, not just percentages. Replay CI doesn't catch provider drift, which the nightly run covers.
- Revisit if: the test set grows large enough to report confidence intervals.

## Evidence
eval/reports/ (from P18), final-test.md (P27).

## In an interview
I separate dev from test and lock the test files in CI. I add claims written by someone who never saw my code, and I report raw counts because with a set this small a percentage alone overstates certainty.
