# Field accuracy: llm/cloudflare/@cf/meta/llama-3.3-70b-instruct-fp8-fast

Examples: 22 from `eval/claims/dev`

| Field | Correct | Accuracy |
|---|---|---|
| metric | 18/22 | 82% |
| place | 21/22 | 95% |
| period | 22/22 | 100% |
| baseline_period | 22/22 | 100% |
| comparison | 21/22 | 95% |
| value | 21/22 | 95% |
| unit | 20/22 | 91% |
| approximate | 21/22 | 95% |
| sex | 22/22 | 100% |
| sector | 22/22 | 100% |
| activity_measure | 22/22 | 100% |
| age_group | 22/22 | 100% |
| group | 22/22 | 100% |
| out_of_scope | 22/22 | 100% |
| needs_clarification | 22/22 | 100% |

Out of scope flagged: 1

Misses:
- dev-0007: metric
- dev-0011: unit
- dev-0012: metric
- dev-0017: value
- dev-0017: unit
- dev-0018: metric
- dev-0020: metric
- dev-0020: place
- dev-0020: comparison
- dev-0022: approximate
