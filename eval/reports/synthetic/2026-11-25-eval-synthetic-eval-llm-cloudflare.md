SYNTHETIC — not results

# Eval: synthetic-eval (llm extractor, cloudflare @cf/meta/llama-3.3-70b-instruct-fp8-fast, replay)

- Claims: 6; matcher: alias
- Git: `afd95f8455ebe47f7f47fd03b890585b18ba0216` (uncommitted changes)
- Prompts: extract `extract-v2`, explain `explain-v1`
- Claim files hash: `b92df0c517afc3c12eb11994a45b0c666541cffccde1c3a712e1880b4b18ff20`
- Datasets: `data/raw/nfhs/nfhs6_factsheets_india_states.pdf` (6b7d4eef047d…), `data/raw/plfs/plfs_2025_annual_lfpr.json` (5e7e75909f10…), `data/raw/plfs/plfs_2025_annual_report_rev.pdf` (134bf2de5e4b…), `data/raw/plfs/plfs_2025_annual_ur.json` (f18e55d643bc…), `data/raw/plfs/plfs_2025_annual_wpr.json` (0bec471ca4ea…), `data/raw/plfs/plfs_api_filters_lfpr_annual_calendar.json` (1acb23e371b1…)
- Latency is the recorded model latency (deterministic in replay).

## overall (n = 6)

- Verdict accuracy: 6/6 (1.0000)
- NOT_VERIFIABLE recall: 1.0000
- Citations correct: 3/3 (1.0000)
- Misleading rule correct: 1/1 (1.0000)
- Explanation template fallbacks: 0/3 (0.0000)
- Latency (recorded) p50 / p95: 7748 / 13649 ms
- Neurons: 307.2145 total, 51.2024 per claim
- Cost: $0.000000 total, $0.000000 per claim

Per class (raw counts):

| Class | TP | FP | FN | Precision | Recall |
|---|---|---|---|---|---|
| SUPPORTED | 1 | 0 | 0 | 1.0000 | 1.0000 |
| CONTRADICTED | 1 | 0 | 0 | 1.0000 | 1.0000 |
| MISLEADING_WITHOUT_CONTEXT | 1 | 0 | 0 | 1.0000 | 1.0000 |
| NOT_VERIFIABLE | 1 | 0 | 0 | 1.0000 | 1.0000 |
| NEEDS_CLARIFICATION | 1 | 0 | 0 | 1.0000 | 1.0000 |
| OUT_OF_SCOPE | 1 | 0 | 0 | 1.0000 | 1.0000 |

Confusion matrix (rows: expected, columns: actual):

| Expected \ actual | SUPPORTED | CONTRADICTED | MISLEADING_WITHOUT_CONTEXT | NOT_VERIFIABLE | NEEDS_CLARIFICATION | OUT_OF_SCOPE |
|---|---|---|---|---|---|---|
| SUPPORTED | 1 | 0 | 0 | 0 | 0 | 0 |
| CONTRADICTED | 0 | 1 | 0 | 0 | 0 | 0 |
| MISLEADING_WITHOUT_CONTEXT | 0 | 0 | 1 | 0 | 0 | 0 |
| NOT_VERIFIABLE | 0 | 0 | 0 | 1 | 0 | 0 |
| NEEDS_CLARIFICATION | 0 | 0 | 0 | 0 | 1 | 0 |
| OUT_OF_SCOPE | 0 | 0 | 0 | 0 | 0 | 1 |

Field accuracy:

| Field | Correct | Accuracy |
|---|---|---|
| activity_measure | 6/6 | 1.0000 |
| age_group | 6/6 | 1.0000 |
| approximate | 6/6 | 1.0000 |
| baseline_period | 6/6 | 1.0000 |
| comparison | 6/6 | 1.0000 |
| metric | 6/6 | 1.0000 |
| out_of_scope | 6/6 | 1.0000 |
| period | 6/6 | 1.0000 |
| place | 6/6 | 1.0000 |
| sector | 6/6 | 1.0000 |
| sex | 6/6 | 1.0000 |
| unit | 6/6 | 1.0000 |
| value | 5/6 | 0.8333 |

## human (n = 3)

- Verdict accuracy: 3/3 (1.0000)
- NOT_VERIFIABLE recall: n/a
- Citations correct: 2/2 (1.0000)
- Misleading rule correct: 1/1 (1.0000)
- Explanation template fallbacks: 0/2 (0.0000)
- Latency (recorded) p50 / p95: 8308 / 9326 ms
- Neurons: 169.6298 total, 56.5433 per claim
- Cost: $0.000000 total, $0.000000 per claim

Per class (raw counts):

| Class | TP | FP | FN | Precision | Recall |
|---|---|---|---|---|---|
| SUPPORTED | 1 | 0 | 0 | 1.0000 | 1.0000 |
| CONTRADICTED | 0 | 0 | 0 | n/a | n/a |
| MISLEADING_WITHOUT_CONTEXT | 1 | 0 | 0 | 1.0000 | 1.0000 |
| NOT_VERIFIABLE | 0 | 0 | 0 | n/a | n/a |
| NEEDS_CLARIFICATION | 1 | 0 | 0 | 1.0000 | 1.0000 |
| OUT_OF_SCOPE | 0 | 0 | 0 | n/a | n/a |

Confusion matrix (rows: expected, columns: actual):

| Expected \ actual | SUPPORTED | CONTRADICTED | MISLEADING_WITHOUT_CONTEXT | NOT_VERIFIABLE | NEEDS_CLARIFICATION | OUT_OF_SCOPE |
|---|---|---|---|---|---|---|
| SUPPORTED | 1 | 0 | 0 | 0 | 0 | 0 |
| CONTRADICTED | 0 | 0 | 0 | 0 | 0 | 0 |
| MISLEADING_WITHOUT_CONTEXT | 0 | 0 | 1 | 0 | 0 | 0 |
| NOT_VERIFIABLE | 0 | 0 | 0 | 0 | 0 | 0 |
| NEEDS_CLARIFICATION | 0 | 0 | 0 | 0 | 1 | 0 |
| OUT_OF_SCOPE | 0 | 0 | 0 | 0 | 0 | 0 |

Field accuracy:

| Field | Correct | Accuracy |
|---|---|---|
| activity_measure | 3/3 | 1.0000 |
| age_group | 3/3 | 1.0000 |
| approximate | 3/3 | 1.0000 |
| baseline_period | 3/3 | 1.0000 |
| comparison | 3/3 | 1.0000 |
| metric | 3/3 | 1.0000 |
| out_of_scope | 3/3 | 1.0000 |
| period | 3/3 | 1.0000 |
| place | 3/3 | 1.0000 |
| sector | 3/3 | 1.0000 |
| sex | 3/3 | 1.0000 |
| unit | 3/3 | 1.0000 |
| value | 3/3 | 1.0000 |

## llm_assisted (n = 3)

- Verdict accuracy: 3/3 (1.0000)
- NOT_VERIFIABLE recall: 1.0000
- Citations correct: 1/1 (1.0000)
- Misleading rule correct: 0/0 (n/a)
- Explanation template fallbacks: 0/1 (0.0000)
- Latency (recorded) p50 / p95: 7748 / 13649 ms
- Neurons: 137.5847 total, 45.8616 per claim
- Cost: $0.000000 total, $0.000000 per claim

Per class (raw counts):

| Class | TP | FP | FN | Precision | Recall |
|---|---|---|---|---|---|
| SUPPORTED | 0 | 0 | 0 | n/a | n/a |
| CONTRADICTED | 1 | 0 | 0 | 1.0000 | 1.0000 |
| MISLEADING_WITHOUT_CONTEXT | 0 | 0 | 0 | n/a | n/a |
| NOT_VERIFIABLE | 1 | 0 | 0 | 1.0000 | 1.0000 |
| NEEDS_CLARIFICATION | 0 | 0 | 0 | n/a | n/a |
| OUT_OF_SCOPE | 1 | 0 | 0 | 1.0000 | 1.0000 |

Confusion matrix (rows: expected, columns: actual):

| Expected \ actual | SUPPORTED | CONTRADICTED | MISLEADING_WITHOUT_CONTEXT | NOT_VERIFIABLE | NEEDS_CLARIFICATION | OUT_OF_SCOPE |
|---|---|---|---|---|---|---|
| SUPPORTED | 0 | 0 | 0 | 0 | 0 | 0 |
| CONTRADICTED | 0 | 1 | 0 | 0 | 0 | 0 |
| MISLEADING_WITHOUT_CONTEXT | 0 | 0 | 0 | 0 | 0 | 0 |
| NOT_VERIFIABLE | 0 | 0 | 0 | 1 | 0 | 0 |
| NEEDS_CLARIFICATION | 0 | 0 | 0 | 0 | 0 | 0 |
| OUT_OF_SCOPE | 0 | 0 | 0 | 0 | 0 | 1 |

Field accuracy:

| Field | Correct | Accuracy |
|---|---|---|
| activity_measure | 3/3 | 1.0000 |
| age_group | 3/3 | 1.0000 |
| approximate | 3/3 | 1.0000 |
| baseline_period | 3/3 | 1.0000 |
| comparison | 3/3 | 1.0000 |
| metric | 3/3 | 1.0000 |
| out_of_scope | 3/3 | 1.0000 |
| period | 3/3 | 1.0000 |
| place | 3/3 | 1.0000 |
| sector | 3/3 | 1.0000 |
| sex | 3/3 | 1.0000 |
| unit | 3/3 | 1.0000 |
| value | 2/3 | 0.6667 |

## Claims

| Claim | Phrasing | Expected | Actual | Reason | Rule | Citation | Explanation |
|---|---|---|---|---|---|---|---|
| syn-0001 | human | SUPPORTED | SUPPORTED | matched_framing | — | ok | llm |
| syn-0002 | llm_assisted | CONTRADICTED | CONTRADICTED | no_match | — | ok | llm |
| syn-0003 | human | NEEDS_CLARIFICATION | NEEDS_CLARIFICATION | needs_clarification | — | — | template |
| syn-0004 | llm_assisted | NOT_VERIFIABLE | NOT_VERIFIABLE | metric_not_matched | — | — | template |
| syn-0005 | human | MISLEADING_WITHOUT_CONTEXT | MISLEADING_WITHOUT_CONTEXT | rule_fired | M3_age_group | ok | llm |
| syn-0006 | llm_assisted | OUT_OF_SCOPE | OUT_OF_SCOPE | out_of_scope | — | — | template |
