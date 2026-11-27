# Eval: dev (llm extractor, cloudflare @cf/meta/llama-3.3-70b-instruct-fp8-fast, record)

- Claims: 22; matcher: alias
- Git: `dc8a5480e56b8872414e59f2370316302566efd1` (uncommitted changes)
- Prompts: extract `extract-v2`, explain `explain-v2`
- Claim files hash: `0d5d2478bc200140f44b10ff17c2cd2818e9e5f86c25883de4bb1f414079f02c`
- Datasets: `data/raw/nfhs/nfhs6_factsheets_india_states.pdf` (6b7d4eef047d…), `data/raw/plfs/plfs_2025_annual_lfpr.json` (5e7e75909f10…), `data/raw/plfs/plfs_2025_annual_report_rev.pdf` (134bf2de5e4b…), `data/raw/plfs/plfs_2025_annual_ur.json` (f18e55d643bc…), `data/raw/plfs/plfs_2025_annual_wpr.json` (0bec471ca4ea…), `data/raw/plfs/plfs_api_filters_lfpr_annual_calendar.json` (1acb23e371b1…)
- Latency is the recorded model latency (deterministic in replay).

## overall (n = 22)

- Verdict accuracy: 20/22 (0.9091)
- NOT_VERIFIABLE recall: 0.7500
- Citations correct: 14/16 (0.8750)
- Misleading rule correct: 3/3 (1.0000)
- Explanation template fallbacks: 0/16 (0.0000)
- Latency (recorded) p50 / p95: 6826 / 10233 ms
- Neurons: 1304.5030 total, 59.2956 per claim
- Cost: $0.000000 total, $0.000000 per claim

Per class (raw counts):

| Class | TP | FP | FN | Precision | Recall |
|---|---|---|---|---|---|
| SUPPORTED | 7 | 0 | 1 | 1.0000 | 0.8750 |
| CONTRADICTED | 5 | 1 | 0 | 0.8333 | 1.0000 |
| MISLEADING_WITHOUT_CONTEXT | 3 | 0 | 0 | 1.0000 | 1.0000 |
| NOT_VERIFIABLE | 3 | 0 | 1 | 1.0000 | 0.7500 |
| NEEDS_CLARIFICATION | 1 | 1 | 0 | 0.5000 | 1.0000 |
| OUT_OF_SCOPE | 1 | 0 | 0 | 1.0000 | 1.0000 |

Confusion matrix (rows: expected, columns: actual):

| Expected \ actual | SUPPORTED | CONTRADICTED | MISLEADING_WITHOUT_CONTEXT | NOT_VERIFIABLE | NEEDS_CLARIFICATION | OUT_OF_SCOPE |
|---|---|---|---|---|---|---|
| SUPPORTED | 7 | 1 | 0 | 0 | 0 | 0 |
| CONTRADICTED | 0 | 5 | 0 | 0 | 0 | 0 |
| MISLEADING_WITHOUT_CONTEXT | 0 | 0 | 3 | 0 | 0 | 0 |
| NOT_VERIFIABLE | 0 | 0 | 0 | 3 | 1 | 0 |
| NEEDS_CLARIFICATION | 0 | 0 | 0 | 0 | 1 | 0 |
| OUT_OF_SCOPE | 0 | 0 | 0 | 0 | 0 | 1 |

Field accuracy:

| Field | Correct | Accuracy |
|---|---|---|
| activity_measure | 22/22 | 1.0000 |
| age_group | 22/22 | 1.0000 |
| approximate | 21/22 | 0.9545 |
| baseline_period | 22/22 | 1.0000 |
| comparison | 21/22 | 0.9545 |
| metric | 18/22 | 0.8182 |
| out_of_scope | 22/22 | 1.0000 |
| period | 22/22 | 1.0000 |
| place | 21/22 | 0.9545 |
| sector | 22/22 | 1.0000 |
| sex | 22/22 | 1.0000 |
| unit | 20/22 | 0.9091 |
| value | 21/22 | 0.9545 |

## human (n = 0)

- Verdict accuracy: 0/0 (n/a)
- NOT_VERIFIABLE recall: n/a
- Citations correct: 0/0 (n/a)
- Misleading rule correct: 0/0 (n/a)
- Explanation template fallbacks: 0/0 (n/a)
- Latency (recorded) p50 / p95: None / None ms
- Neurons: 0.0000 total, n/a per claim
- Cost: $0.000000 total, $n/a per claim

Per class (raw counts):

| Class | TP | FP | FN | Precision | Recall |
|---|---|---|---|---|---|
| SUPPORTED | 0 | 0 | 0 | n/a | n/a |
| CONTRADICTED | 0 | 0 | 0 | n/a | n/a |
| MISLEADING_WITHOUT_CONTEXT | 0 | 0 | 0 | n/a | n/a |
| NOT_VERIFIABLE | 0 | 0 | 0 | n/a | n/a |
| NEEDS_CLARIFICATION | 0 | 0 | 0 | n/a | n/a |
| OUT_OF_SCOPE | 0 | 0 | 0 | n/a | n/a |

Confusion matrix (rows: expected, columns: actual):

| Expected \ actual | SUPPORTED | CONTRADICTED | MISLEADING_WITHOUT_CONTEXT | NOT_VERIFIABLE | NEEDS_CLARIFICATION | OUT_OF_SCOPE |
|---|---|---|---|---|---|---|
| SUPPORTED | 0 | 0 | 0 | 0 | 0 | 0 |
| CONTRADICTED | 0 | 0 | 0 | 0 | 0 | 0 |
| MISLEADING_WITHOUT_CONTEXT | 0 | 0 | 0 | 0 | 0 | 0 |
| NOT_VERIFIABLE | 0 | 0 | 0 | 0 | 0 | 0 |
| NEEDS_CLARIFICATION | 0 | 0 | 0 | 0 | 0 | 0 |
| OUT_OF_SCOPE | 0 | 0 | 0 | 0 | 0 | 0 |

Field accuracy:

| Field | Correct | Accuracy |
|---|---|---|

## llm_assisted (n = 22)

- Verdict accuracy: 20/22 (0.9091)
- NOT_VERIFIABLE recall: 0.7500
- Citations correct: 14/16 (0.8750)
- Misleading rule correct: 3/3 (1.0000)
- Explanation template fallbacks: 0/16 (0.0000)
- Latency (recorded) p50 / p95: 6826 / 10233 ms
- Neurons: 1304.5030 total, 59.2956 per claim
- Cost: $0.000000 total, $0.000000 per claim

Per class (raw counts):

| Class | TP | FP | FN | Precision | Recall |
|---|---|---|---|---|---|
| SUPPORTED | 7 | 0 | 1 | 1.0000 | 0.8750 |
| CONTRADICTED | 5 | 1 | 0 | 0.8333 | 1.0000 |
| MISLEADING_WITHOUT_CONTEXT | 3 | 0 | 0 | 1.0000 | 1.0000 |
| NOT_VERIFIABLE | 3 | 0 | 1 | 1.0000 | 0.7500 |
| NEEDS_CLARIFICATION | 1 | 1 | 0 | 0.5000 | 1.0000 |
| OUT_OF_SCOPE | 1 | 0 | 0 | 1.0000 | 1.0000 |

Confusion matrix (rows: expected, columns: actual):

| Expected \ actual | SUPPORTED | CONTRADICTED | MISLEADING_WITHOUT_CONTEXT | NOT_VERIFIABLE | NEEDS_CLARIFICATION | OUT_OF_SCOPE |
|---|---|---|---|---|---|---|
| SUPPORTED | 7 | 1 | 0 | 0 | 0 | 0 |
| CONTRADICTED | 0 | 5 | 0 | 0 | 0 | 0 |
| MISLEADING_WITHOUT_CONTEXT | 0 | 0 | 3 | 0 | 0 | 0 |
| NOT_VERIFIABLE | 0 | 0 | 0 | 3 | 1 | 0 |
| NEEDS_CLARIFICATION | 0 | 0 | 0 | 0 | 1 | 0 |
| OUT_OF_SCOPE | 0 | 0 | 0 | 0 | 0 | 1 |

Field accuracy:

| Field | Correct | Accuracy |
|---|---|---|
| activity_measure | 22/22 | 1.0000 |
| age_group | 22/22 | 1.0000 |
| approximate | 21/22 | 0.9545 |
| baseline_period | 22/22 | 1.0000 |
| comparison | 21/22 | 0.9545 |
| metric | 18/22 | 0.8182 |
| out_of_scope | 22/22 | 1.0000 |
| period | 22/22 | 1.0000 |
| place | 21/22 | 0.9545 |
| sector | 22/22 | 1.0000 |
| sex | 22/22 | 1.0000 |
| unit | 20/22 | 0.9091 |
| value | 21/22 | 0.9545 |

## constructed: worksheet (n = 22)

- Verdict accuracy: 20/22 (0.9091)
- NOT_VERIFIABLE recall: 0.7500
- Citations correct: 14/16 (0.8750)
- Misleading rule correct: 3/3 (1.0000)
- Explanation template fallbacks: 0/16 (0.0000)
- Latency (recorded) p50 / p95: 6826 / 10233 ms
- Neurons: 1304.5030 total, 59.2956 per claim
- Cost: $0.000000 total, $0.000000 per claim

Per class (raw counts):

| Class | TP | FP | FN | Precision | Recall |
|---|---|---|---|---|---|
| SUPPORTED | 7 | 0 | 1 | 1.0000 | 0.8750 |
| CONTRADICTED | 5 | 1 | 0 | 0.8333 | 1.0000 |
| MISLEADING_WITHOUT_CONTEXT | 3 | 0 | 0 | 1.0000 | 1.0000 |
| NOT_VERIFIABLE | 3 | 0 | 1 | 1.0000 | 0.7500 |
| NEEDS_CLARIFICATION | 1 | 1 | 0 | 0.5000 | 1.0000 |
| OUT_OF_SCOPE | 1 | 0 | 0 | 1.0000 | 1.0000 |

Confusion matrix (rows: expected, columns: actual):

| Expected \ actual | SUPPORTED | CONTRADICTED | MISLEADING_WITHOUT_CONTEXT | NOT_VERIFIABLE | NEEDS_CLARIFICATION | OUT_OF_SCOPE |
|---|---|---|---|---|---|---|
| SUPPORTED | 7 | 1 | 0 | 0 | 0 | 0 |
| CONTRADICTED | 0 | 5 | 0 | 0 | 0 | 0 |
| MISLEADING_WITHOUT_CONTEXT | 0 | 0 | 3 | 0 | 0 | 0 |
| NOT_VERIFIABLE | 0 | 0 | 0 | 3 | 1 | 0 |
| NEEDS_CLARIFICATION | 0 | 0 | 0 | 0 | 1 | 0 |
| OUT_OF_SCOPE | 0 | 0 | 0 | 0 | 0 | 1 |

Field accuracy:

| Field | Correct | Accuracy |
|---|---|---|
| activity_measure | 22/22 | 1.0000 |
| age_group | 22/22 | 1.0000 |
| approximate | 21/22 | 0.9545 |
| baseline_period | 22/22 | 1.0000 |
| comparison | 21/22 | 0.9545 |
| metric | 18/22 | 0.8182 |
| out_of_scope | 22/22 | 1.0000 |
| period | 22/22 | 1.0000 |
| place | 21/22 | 0.9545 |
| sector | 22/22 | 1.0000 |
| sex | 22/22 | 1.0000 |
| unit | 20/22 | 0.9091 |
| value | 21/22 | 0.9545 |

## constructed: hand_written (n = 0)

- Verdict accuracy: 0/0 (n/a)
- NOT_VERIFIABLE recall: n/a
- Citations correct: 0/0 (n/a)
- Misleading rule correct: 0/0 (n/a)
- Explanation template fallbacks: 0/0 (n/a)
- Latency (recorded) p50 / p95: None / None ms
- Neurons: 0.0000 total, n/a per claim
- Cost: $0.000000 total, $n/a per claim

Per class (raw counts):

| Class | TP | FP | FN | Precision | Recall |
|---|---|---|---|---|---|
| SUPPORTED | 0 | 0 | 0 | n/a | n/a |
| CONTRADICTED | 0 | 0 | 0 | n/a | n/a |
| MISLEADING_WITHOUT_CONTEXT | 0 | 0 | 0 | n/a | n/a |
| NOT_VERIFIABLE | 0 | 0 | 0 | n/a | n/a |
| NEEDS_CLARIFICATION | 0 | 0 | 0 | n/a | n/a |
| OUT_OF_SCOPE | 0 | 0 | 0 | n/a | n/a |

Confusion matrix (rows: expected, columns: actual):

| Expected \ actual | SUPPORTED | CONTRADICTED | MISLEADING_WITHOUT_CONTEXT | NOT_VERIFIABLE | NEEDS_CLARIFICATION | OUT_OF_SCOPE |
|---|---|---|---|---|---|---|
| SUPPORTED | 0 | 0 | 0 | 0 | 0 | 0 |
| CONTRADICTED | 0 | 0 | 0 | 0 | 0 | 0 |
| MISLEADING_WITHOUT_CONTEXT | 0 | 0 | 0 | 0 | 0 | 0 |
| NOT_VERIFIABLE | 0 | 0 | 0 | 0 | 0 | 0 |
| NEEDS_CLARIFICATION | 0 | 0 | 0 | 0 | 0 | 0 |
| OUT_OF_SCOPE | 0 | 0 | 0 | 0 | 0 | 0 |

Field accuracy:

| Field | Correct | Accuracy |
|---|---|---|

## constructed: friend_written (n = 0)

- Verdict accuracy: 0/0 (n/a)
- NOT_VERIFIABLE recall: n/a
- Citations correct: 0/0 (n/a)
- Misleading rule correct: 0/0 (n/a)
- Explanation template fallbacks: 0/0 (n/a)
- Latency (recorded) p50 / p95: None / None ms
- Neurons: 0.0000 total, n/a per claim
- Cost: $0.000000 total, $n/a per claim

Per class (raw counts):

| Class | TP | FP | FN | Precision | Recall |
|---|---|---|---|---|---|
| SUPPORTED | 0 | 0 | 0 | n/a | n/a |
| CONTRADICTED | 0 | 0 | 0 | n/a | n/a |
| MISLEADING_WITHOUT_CONTEXT | 0 | 0 | 0 | n/a | n/a |
| NOT_VERIFIABLE | 0 | 0 | 0 | n/a | n/a |
| NEEDS_CLARIFICATION | 0 | 0 | 0 | n/a | n/a |
| OUT_OF_SCOPE | 0 | 0 | 0 | n/a | n/a |

Confusion matrix (rows: expected, columns: actual):

| Expected \ actual | SUPPORTED | CONTRADICTED | MISLEADING_WITHOUT_CONTEXT | NOT_VERIFIABLE | NEEDS_CLARIFICATION | OUT_OF_SCOPE |
|---|---|---|---|---|---|---|
| SUPPORTED | 0 | 0 | 0 | 0 | 0 | 0 |
| CONTRADICTED | 0 | 0 | 0 | 0 | 0 | 0 |
| MISLEADING_WITHOUT_CONTEXT | 0 | 0 | 0 | 0 | 0 | 0 |
| NOT_VERIFIABLE | 0 | 0 | 0 | 0 | 0 | 0 |
| NEEDS_CLARIFICATION | 0 | 0 | 0 | 0 | 0 | 0 |
| OUT_OF_SCOPE | 0 | 0 | 0 | 0 | 0 | 0 |

Field accuracy:

| Field | Correct | Accuracy |
|---|---|---|

## constructed: unspecified (n = 0)

- Verdict accuracy: 0/0 (n/a)
- NOT_VERIFIABLE recall: n/a
- Citations correct: 0/0 (n/a)
- Misleading rule correct: 0/0 (n/a)
- Explanation template fallbacks: 0/0 (n/a)
- Latency (recorded) p50 / p95: None / None ms
- Neurons: 0.0000 total, n/a per claim
- Cost: $0.000000 total, $n/a per claim

Per class (raw counts):

| Class | TP | FP | FN | Precision | Recall |
|---|---|---|---|---|---|
| SUPPORTED | 0 | 0 | 0 | n/a | n/a |
| CONTRADICTED | 0 | 0 | 0 | n/a | n/a |
| MISLEADING_WITHOUT_CONTEXT | 0 | 0 | 0 | n/a | n/a |
| NOT_VERIFIABLE | 0 | 0 | 0 | n/a | n/a |
| NEEDS_CLARIFICATION | 0 | 0 | 0 | n/a | n/a |
| OUT_OF_SCOPE | 0 | 0 | 0 | n/a | n/a |

Confusion matrix (rows: expected, columns: actual):

| Expected \ actual | SUPPORTED | CONTRADICTED | MISLEADING_WITHOUT_CONTEXT | NOT_VERIFIABLE | NEEDS_CLARIFICATION | OUT_OF_SCOPE |
|---|---|---|---|---|---|---|
| SUPPORTED | 0 | 0 | 0 | 0 | 0 | 0 |
| CONTRADICTED | 0 | 0 | 0 | 0 | 0 | 0 |
| MISLEADING_WITHOUT_CONTEXT | 0 | 0 | 0 | 0 | 0 | 0 |
| NOT_VERIFIABLE | 0 | 0 | 0 | 0 | 0 | 0 |
| NEEDS_CLARIFICATION | 0 | 0 | 0 | 0 | 0 | 0 |
| OUT_OF_SCOPE | 0 | 0 | 0 | 0 | 0 | 0 |

Field accuracy:

| Field | Correct | Accuracy |
|---|---|---|

## Claims

| Claim | Phrasing | Constructed | Expected | Actual | Reason | Rule | Citation | Explanation |
|---|---|---|---|---|---|---|---|---|
| dev-0001 | llm_assisted | worksheet | SUPPORTED | SUPPORTED | matched_framing | — | ok | llm |
| dev-0002 | llm_assisted | worksheet | SUPPORTED | SUPPORTED | matched_framing | — | ok | llm |
| dev-0003 | llm_assisted | worksheet | SUPPORTED | SUPPORTED | matched_framing | — | ok | llm |
| dev-0004 | llm_assisted | worksheet | SUPPORTED | SUPPORTED | matched_measure_search | — | wrong | llm |
| dev-0005 | llm_assisted | worksheet | SUPPORTED | SUPPORTED | matched_framing | — | ok | llm |
| dev-0006 | llm_assisted | worksheet | SUPPORTED | SUPPORTED | matched_framing | — | ok | llm |
| dev-0007 | llm_assisted | worksheet | SUPPORTED | SUPPORTED | matched_framing | — | ok | llm |
| dev-0008 | llm_assisted | worksheet | SUPPORTED | CONTRADICTED | no_match | — | wrong | llm |
| dev-0009 | llm_assisted | worksheet | CONTRADICTED | CONTRADICTED | no_match | — | ok | llm |
| dev-0010 | llm_assisted | worksheet | CONTRADICTED | CONTRADICTED | no_match | — | ok | llm |
| dev-0011 | llm_assisted | worksheet | CONTRADICTED | CONTRADICTED | no_match | — | ok | llm |
| dev-0012 | llm_assisted | worksheet | CONTRADICTED | CONTRADICTED | no_match | — | ok | llm |
| dev-0013 | llm_assisted | worksheet | CONTRADICTED | CONTRADICTED | no_match | — | ok | llm |
| dev-0014 | llm_assisted | worksheet | MISLEADING_WITHOUT_CONTEXT | MISLEADING_WITHOUT_CONTEXT | rule_fired | M3_age_group | ok | llm |
| dev-0015 | llm_assisted | worksheet | MISLEADING_WITHOUT_CONTEXT | MISLEADING_WITHOUT_CONTEXT | rule_fired | M2_activity_measure | ok | llm |
| dev-0016 | llm_assisted | worksheet | MISLEADING_WITHOUT_CONTEXT | MISLEADING_WITHOUT_CONTEXT | rule_fired | M4_sector | ok | llm |
| dev-0017 | llm_assisted | worksheet | NOT_VERIFIABLE | NOT_VERIFIABLE | baseline_not_stored | — | — | template |
| dev-0018 | llm_assisted | worksheet | NOT_VERIFIABLE | NOT_VERIFIABLE | framing_row_missing | — | — | template |
| dev-0019 | llm_assisted | worksheet | NOT_VERIFIABLE | NOT_VERIFIABLE | framing_row_missing | — | — | template |
| dev-0020 | llm_assisted | worksheet | NOT_VERIFIABLE | NEEDS_CLARIFICATION | needs_clarification | — | — | template |
| dev-0021 | llm_assisted | worksheet | OUT_OF_SCOPE | OUT_OF_SCOPE | out_of_scope | — | — | template |
| dev-0022 | llm_assisted | worksheet | NEEDS_CLARIFICATION | NEEDS_CLARIFICATION | needs_clarification | — | — | template |
