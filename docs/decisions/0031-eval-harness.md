# 0031. Eval harness: deterministic reports, eval_runs, a committed smoke list, synthetic runs kept apart

- Status: Partly superseded by 0032, 0037 and 0043
- Date: 2026-11-25
- Prompt: P18

## Context
- **What ADR 0006 requires:** verdict accuracy, per-class precision and recall with raw counts, NOT_VERIFIABLE recall, extraction field accuracy, citation correctness, latency p50/p95 and cost per claim; a 20-claim smoke set replayed in CI; and a test split that runs once.
- **What must be true of the harness:**
  - It measures the code users get, which is the `/check` pipeline (ADR 0030).
  - Replayed runs must be comparable, so a re-run with no change must give the same report.
  - The neuron cap must hold on live runs.
  - Claims written by hand and claims drafted with an LLM's help may behave differently, so every metric is split by `phrasing`.
  - The real dev claims don't exist yet, so the harness is first exercised on synthetic claims. Those must never be mistaken for results.

## Decision
- **The same code path:**
  - The harness runs `evaluate_claim` (`poneglyph/pipeline.py`), which is everything `/check` does except the cache and `query_log`.
  - `--extractor llm|rules`; `--matcher alias` (the only matcher so far).
- **Deterministic reports:**
  - Reports go to `eval/reports/<date>-eval-<claims>-<extractor>-<provider>.json` and `.md`.
  - They hold no timestamps and no wall-clock values.
  - **Latency is the recorded model latency** stored in the cassettes (the latency at record time), and percentiles are nearest-rank.
  - Numbers are formatted Decimals.
  - Two replay runs give byte-identical files (tested).
  - Wall-clock time goes only into `eval_runs`.
- **Provenance:**
  - Each report carries the git SHA (and whether the tree had uncommitted changes), the SHA-256 of every manifest file, a hash of the claim files used, the prompt versions, the provider and model, and the flags.
  - Each run also writes one `eval_runs` row (migration 0010) with the same provenance, the headline accuracy, `wall_seconds`, `synthetic` and `cap_override`.
- **Metrics,** every one computed overall and per `phrasing` (`human | llm_assisted`, a required claim-file field):
  - verdict accuracy;
  - a confusion matrix over all six outcomes;
  - per-class TP/FP/FN with precision and recall ("n/a" on zero division);
  - NOT_VERIFIABLE recall;
  - per-field accuracy (P12's comparison rules);
  - citation correctness;
  - misleading-rule correctness;
  - the explanation template-fallback rate;
  - latency p50/p95;
  - neurons and dollar cost per claim.
- **Citation correctness:** for an expected SUPPORTED, CONTRADICTED or MISLEADING claim, the first row the verdict rests on must equal `expected_evidence[0]` on place (via the geography aliases), period, each recorded dimension, breakdown and source file. For MISLEADING, the second row must also equal `expected_evidence[1]`.
- **Smoke set:**
  - It's an explicit committed list, `eval/claims/smoke.txt`, of dev claim ids.
  - `make validate-claims` checks every id is an existing dev claim, so the list stays inside the dev split.
  - `make eval-smoke` replays it and refuses while it's empty.
- **The test split** needs `--split test --i-know`; without it the harness refuses.
- **Synthetic runs kept apart:**
  - `eval/claims/synthetic-eval/` holds full-format synthetic claims (ids `syn-NNNN`, prefix checked by the validator).
  - Runs on that folder write only to `eval/reports/synthetic/`. The markdown opens with "SYNTHETIC — not results", the JSON has `"synthetic": true`, and so does `eval_runs`.
- **The live-run guard:**
  - `--record` totals the worst-case neurons for the whole run (each claim's extraction and explanation, each with its retry) and refuses before any call if that exceeds what is left of today's cap (the dev cap when `PONEGLYPH_ENV=dev`).
  - `--cap-override N` is a deliberate one-off. It's printed and stored in `eval_runs.cap_override`, and the budget guard enforces it call by call.

## Alternatives considered
- **Wall-clock latency in the report:** it differs on every run, so two identical replays wouldn't compare; and replay latency is near zero anyway.
- **A separate eval code path:** it would measure something other than what `/check` serves.
- **"The first 20 dev claims" as the smoke set:** the set would change silently as claims are added. An explicit list is reviewable.
- **Synthetic reports next to real ones:** too easy to quote by mistake.
- **No pre-flight (rely on the per-call guard):** a run could stop halfway through, leaving a partial recording.

## Consequences
- Good:
  - Replayed evals are reproducible to the byte and traceable to code, data and prompts.
  - Phrasing effects are visible on every metric.
  - Live runs can't overrun the daily cap, and synthetic numbers can't pass as results.
- Bad / accepted cost:
  - Recorded latency is the latency at record time, not on today's machine.
  - The pre-flight's worst case is far above typical use (on the synthetic set: 2,820 worst case, 307 used), so live runs may need `--cap-override` or several days.
  - The report filename carries the date, so the same run on two days writes two files with identical content.
- Revisit if: the dev claims grow past what one day's cap can record, or a second matcher (P15) needs comparing side by side.

## Evidence
None yet: no dev claims. The synthetic run is in `eval/reports/synthetic/` and is not a result.

## In an interview
The harness runs exactly the code users hit, and a replayed report is byte-identical every time, with the git SHA, data hashes and prompt versions inside it. Every metric is split by whether a human or an LLM phrased the claim, synthetic test runs are walled off from real results, and a live run refuses up front if it could blow the free-tier budget.
