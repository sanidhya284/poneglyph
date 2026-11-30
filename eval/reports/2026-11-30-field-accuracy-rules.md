# Field accuracy: rules

Examples: 22 from `eval/claims/dev`

| Field | Correct | Accuracy |
|---|---|---|
| metric | 21/22 | 95% |
| place | 22/22 | 100% |
| period | 22/22 | 100% |
| baseline_period | 22/22 | 100% |
| comparison | 21/22 | 95% |
| value | 20/22 | 91% |
| unit | 21/22 | 95% |
| approximate | 22/22 | 100% |
| sex | 22/22 | 100% |
| sector | 22/22 | 100% |
| activity_measure | 22/22 | 100% |
| age_group | 22/22 | 100% |
| group | 21/22 | 95% |
| out_of_scope | 21/22 | 95% |
| needs_clarification | 20/22 | 91% |

Out of scope flagged: 0

Misses:
- dev-0008: group
- dev-0011: comparison
- dev-0011: value
- dev-0011: unit
- dev-0017: value
- dev-0020: needs_clarification
- dev-0020: metric
- dev-0021: needs_clarification
- dev-0021: out_of_scope
