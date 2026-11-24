# Cloudflare Workers AI: measured neuron cost per call (2026-11-24, P11b)

Model: `@cf/meta/llama-3.3-70b-instruct-fp8-fast`, REST `ai/run`, JSON mode (`json_schema`),
probe schema `ProbeClaim` (prompt version `probe-v1`, `max_tokens` 2000), temperature 0.

Rates (https://developers.cloudflare.com/workers-ai/platform/pricing/, read 2026-11-24, page
modified 2026-11-18): 26,668 neurons per M input tokens, 204,805 neurons per M output tokens.
Free allocation: 10,000 neurons per UTC day; the app caps itself at 8,000 (`CF_DAILY_NEURON_CAP`).

## Measured calls
All inputs are synthetic (`poneglyph/llm/probe.py`); their numbers are invented.

| Call | Input | Tokens in | Tokens out | Neurons | Latency | Source |
|---|---|---|---|---|---|---|
| Diagnostic (reply failed validation) | synthetic input 1 (66 chars) | 108 | 36 | 10.2531 | not recorded | `usage.neurons` reported by Cloudflare |
| Wiring | synthetic input 1 (66 chars) | 108 | 35 | 10.048 | 2,723 ms | cassette `eval/cassettes/cloudflare/@cf_meta_llama-3.3-70b-instruct-fp8-fast/` and `llm_calls` row |
| Realistic extraction | `CLAIM_LENGTH_INPUT` (327 chars) | 160 | 38 | 12.049 | 1,390 ms | same |

The neuron formula (tokens × rate) reproduces Cloudflare's own `usage.neurons` for the
diagnostic call exactly (108 × 0.026668 + 36 × 0.204805 = 10.2531), so neurons computed from
token counts match what Cloudflare meters.

One more call (the first wiring attempt, before the schema fix) also ran; its usage is unknown
because the reply failed validation before usage was read, so it isn't counted here.

## Estimate per full claim (extract + explain)
- **Extract (measured):** 12.05 neurons for a 327-character claim.
- **Explain (estimate, not measured; the explainer is not built yet):** assumed 600 input
  tokens (system prompt, claim, about five evidence rows) and 150 output tokens (a short
  explanation): 600 × 0.026668 + 150 × 0.204805 = 46.72 neurons. With 250 output tokens
  instead: 67.20 neurons.
- **Total per claim:** about 58.8 neurons (150-token explanation) or 79.3 (250-token).

## Claims per day under the 8,000-neuron cap
| Scenario | Neurons per claim | Claims per day |
|---|---|---|
| Extraction only (e.g. needs clarification, no explanation) | 12.05 | 663 |
| Extract + explain, 150-token explanation (estimate) | 58.8 | 136 |
| Extract + explain, 250-token explanation (estimate) | 79.3 | 100 |

Output tokens dominate: they cost 7.7 times as many neurons as input tokens, so explanation
length drives capacity.

## Caveats
- The guard reserves a worst case before each call (all of `max_tokens` as output): 444
  neurons for these calls at `max_tokens` 2000. It refuses once today's neurons plus that
  reservation would pass 8,000, so the last few hundred neurons of the cap go unused. A smaller
  `max_tokens` for extraction would shrink the reservation.
- The explain numbers are assumptions until the explainer exists (P13+); re-measure then and
  write a new report.
