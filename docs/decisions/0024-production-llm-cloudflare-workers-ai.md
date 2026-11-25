# 0024. Production LLM: Cloudflare Workers AI free tier; Ollama for local dev

- Status: Proposed
- Date: 2026-11-24
- Prompt: P11b

## Context
- **No card on any account.** That rules out the Anthropic API and paid tiers generally. Bedrock refused both models on the AWS free plan (ADR 0023).
- **Ollama works locally, but not in production.** `llama3.2:3b` needs roughly the 2 GB of RAM the planned t3.small has before Postgres, and took about 10 s per call on the dev Mac.
- **Gemini** was built and mock-tested, then parked on branch `gemini-provider` (c078ff0), because key creation was blocked.
- **Cloudflare Workers AI** gives "10,000 Neurons per day at no charge", resetting at 00:00 UTC, with no card. Past the allocation, the Workers Free plan fails rather than bills (https://developers.cloudflare.com/workers-ai/platform/pricing/, read 2026-11-24).
- **Two models disappeared during this step.** The models first planned, `llama-3.1-8b-instruct-fp8-fast` (model page 404) and `llama-3.2-3b-instruct` ("Deprecated 11/20/2026"), were no longer in the account's model catalog.
  - Of the remaining text models, only `@cf/meta/llama-3.3-70b-instruct-fp8-fast` is on Cloudflare's JSON-mode list (https://developers.cloudflare.com/workers-ai/features/json-mode/).
- **The token is scoped to Workers AI only.** It came from the template and was confirmed in the dashboard. A read-only probe still returned 200 (0 items) on the Workers scripts list, so a probe alone doesn't prove scope.

## Decision
- **Planned production provider: Cloudflare Workers AI, free tier.** The model is pinned to the exact id `@cf/meta/llama-3.3-70b-instruct-fp8-fast`, with no alias. It's called through the REST `ai/run` endpoint with JSON mode (`json_schema`), and every reply is re-validated with Pydantic (`poneglyph/llm/cloudflare_provider.py`).
- **Local development:** Cloudflare as well, with its own smaller cap (`CF_DAILY_NEURON_CAP_DEV=2000` when `PONEGLYPH_ENV=dev`), because `llama3.2:3b` failed the `extract-v2` schema on 6 of 11 recorded inputs (ADR 0013).
- **Offline fallback:** Ollama (`llama3.2:3b`, ADR 0023), with `LLM_PROVIDER=ollama`.
- **Gemini is parked** on its branch.
- **Final choice after the P12 comparison**, on the dev claims (ADR 0013).
- **Spend control:**
  - The budget guard caps neurons at 8,000 per UTC day (`CF_DAILY_NEURON_CAP`), under the free 10,000. It refuses with "daily limit reached: N of 8,000 neurons used today (UTC)…".
  - Every live call writes its neurons to `llm_calls.neurons` (migration 0006). A live call that fails after the model may have run records its worst-case neurons.
  - A 429 from Cloudflare becomes `LLMError(kind="limit_reached")`.
- **Numeric fields are number-only in the JSON schema** sent to the model, while Python still validates them as `Decimal`. With Pydantic's default `Decimal` schema (number or string), the 70B model returned `"value": "7 percent"`.
- **Eval policy:**
  - every live LLM response is recorded once as a cassette;
  - repeat eval runs and ablations replay the cassettes;
  - a live re-record needs the explicit `--record` flag, which prints the worst-case cost (dollars, and neurons on Cloudflare) before calling.

## Alternatives considered
- **Anthropic API (Claude Haiku 5.5):** the best fit for the SDK and structured outputs, but it needs a paid key, and there's no card.
- **Amazon Bedrock:** refused on this account. Haiku 5.5 is "not available for this account", and Nova Lite's daily token quota can't be adjusted (ADR 0023).
- **Gemini free tier:**
  - Key creation was blocked.
  - The free tier's terms also say content is "used to improve our products" and that "human reviewers may read" input and output. Users may paste personal details in a claim, which the terms say not to send (https://aistudio.google.com/docs/terms, read 2026-11-24).
  - The code is kept on branch `gemini-provider`.
- **Ollama on the production server:** the model needs about the whole 2 GB of a t3.small, and is slow on CPU.

## Consequences
- Good:
  - Production can call a 70B model for $0 with no card, and the t3.small needs no model RAM.
  - The neuron accounting is checked: computed neurons match Cloudflare's reported `usage.neurons` exactly (cost report).
- Bad / accepted cost:
  - **Capacity is small.** Measured: 12.05 neurons per realistic extraction, so 663 extraction-only claims a day. Estimated, with extract + explain: about 136 claims a day (150-token explanation) or 100 (250-token). Source: [eval/reports/2026-11-24-cloudflare-neuron-cost.md](../../eval/reports/2026-11-24-cloudflare-neuron-cost.md).
  - **Models can disappear.** Two did during this step. Because the model id is pinned, a removal shows up as `LLMError(kind="model_unavailable")`: Cloudflare returns error code 7000, observed with a made-up id. A changed model or schema makes the committed-cassette replay tests miss and fail, which is the drift alarm.
  - **JSON mode isn't a guarantee.** Cloudflare "can't guarantee that the model responds according to the requested JSON Schema", so every reply is re-validated, and a failure is `invalid_output`.
- Revisit if:
  - P12 shows the 70B model misses the extraction accuracy bar, or Ollama or Gemini beats it;
  - daily demand nears 100 claims;
  - the pinned model is deprecated;
  - a card becomes available (the Anthropic API).

## Evidence
[eval/reports/2026-11-24-cloudflare-neuron-cost.md](../../eval/reports/2026-11-24-cloudflare-neuron-cost.md): neurons per call, measured, and claims per day.

## In an interview
With no card, I needed a hosted model that's free and production-safe, so I put Cloudflare Workers AI behind the same provider interface and capped it in its own unit, neurons, below the free allowance. I measured what a realistic call costs instead of guessing, and pinned the model, because two models vanished while I was building this.
