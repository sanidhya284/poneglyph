# 0032. The record pre-flight estimates from recorded calls when there are enough

- Status: Accepted
- Date: 2026-11-25
- Prompt: P18 follow-up
- Partly supersedes: 0031 (its worst-case-only pre-flight)

## Context
- **The problem:** ADR 0031's `--record` pre-flight totals every call at its worst case (every output token used, every retry taken). On the synthetic set it estimated 2,820 neurons for a run that used 307.2 (devlog P18). At about nine times actual use, it refuses runs that would fit easily, so `--cap-override` stops being a deliberate exception and becomes routine.
- **What the data offers:** the `llm_calls` ledger records each call's neurons by purpose and model (P11b).

## Decision
- **For each call type** (extraction = purpose `eval`, explanation = `eval_explain`): when the ledger has at least **10** recorded calls of that purpose for the same provider and model, the pre-flight estimates each call as their **p95 (nearest rank) × 1.5**, times the number of claims. With fewer than 10, it uses the worst case, as before.
- **It prints which method it used** for each call type, and from how many calls.
- **The runtime `BudgetGuard` stays worst-case:** it reserves each call's worst case before making it, so the live quota is protected call by call whatever the pre-flight estimated.

## Alternatives considered
- **Worst case only** (ADR 0031): safe but about 9× too high, so it would make overrides routine.
- **Mean × margin:** less safe than p95 when a few claims are long.
- **A fixed number per claim:** it would go stale whenever a prompt or the model changes. The ledger is keyed by model and purpose, so the estimate follows the model actually used.

## Consequences
- Good: once a few runs are recorded, the pre-flight is close to real use, and refusals mean something again.
- Bad / accepted cost:
  - A run of unusually long claims can exceed the estimate. The per-call guard still stops it at the cap, possibly part-way through a run.
  - The first runs of a new model or prompt purpose fall back to the worst case.
- Revisit if: a run is stopped mid-way by the per-call guard after passing the pre-flight.

## Evidence
None yet (no dev eval). The 2,820 vs 307.2 comparison is in the devlog, P18.

## In an interview
The pre-flight used to assume every call would hit its maximum, which made it refuse almost everything. Now it learns from the spend ledger: with ten or more recorded calls it plans on their 95th percentile plus 50%, and the per-call guard still enforces the hard cap.
