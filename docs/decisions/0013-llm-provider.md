# 0013. LLM provider: hosted Claude (Haiku or Sonnet) vs local Ollama

- Status: Proposed
- Date: 2026-11-23
- Prompt: P11

## Context
The LLM extracts a claim into the Claim schema and writes the explanation from evidence rows (rule 1). Constraints:
- A $5/month spending limit on the provider dashboard, plus an in-app cap of $0.50 per UTC day (ADR 0022).
- The dev machine is an Intel Mac (i7-1068NG7, 4 cores, 16 GB RAM) with no GPU acceleration for Ollama.
- The output must be schema-validated (ADR 0009).

Prices are from https://platform.claude.com/docs/en/about-claude/pricing (read 2026-11-23), USD per million tokens:

| Candidate | Model id | Input | Output | Note |
|---|---|---|---|---|
| Smallest hosted | `claude-haiku-5-5` | $0.10 | $0.50 | Prompts ≤100,000 tokens. Above that: $0.50 / $2.50. |
| Mid-tier hosted | `claude-sonnet-5-5` | $2 | $10 | |
| Local | Ollama `llama3.2:3b` | $0 | $0 | Runs on CPU only here. |

- **Anthropic:** both models are called through the official `anthropic` SDK with structured outputs (`messages.parse`). Thinking can't be switched off on them, so extraction runs at `effort: "low"`; thinking tokens are billed as output.
- **Ollama:** called through the official `ollama` client with a JSON-schema `format`.

**Observed on the extraction prompt `extract-v2`** (P16–P17 recordings in `eval/cassettes/`; not an eval result):
- `llama3.2:3b` failed the schema on both attempts for 6 of the 11 recorded inputs (55%). The 11 inputs, all synthetic, are 5 injection samples, 3 accuracy examples and 3 API inputs. A live smoke-test claim also failed.
- Cloudflare's `@cf/meta/llama-3.3-70b-instruct-fp8-fast` succeeded on the first attempt for all 8 inputs it was given.
- These are synthetic inputs and small counts. The P12 comparison on the dev claims decides.

## Decision
Not decided yet. The comparison runs once the dev claims are written (P12).
- **Candidates:** Ollama `llama3.2:3b`, Cloudflare Workers AI `@cf/meta/llama-3.3-70b-instruct-fp8-fast` (ADR 0024), and Anthropic models once a key exists.
- **Configured default for local development:** Cloudflare, with a smaller dev neuron cap (`CF_DAILY_NEURON_CAP_DEV`, 2,000, applied when `PONEGLYPH_ENV=dev`), given the 3B model's failure rate above.
- **Offline fallback:** Ollama, with `LLM_PROVIDER=ollama`.

Comparison method, on the dev claim set, with each model behind the same provider interface and the same prompt:
- field-level extraction accuracy against `expected_fields`;
- the needs-clarification rate;
- median and p90 latency;
- cost per claim, from the response's `usage` priced by `poneglyph/llm/pricing.py`.

The results will go to an `eval/reports/` file; this ADR is then accepted citing it.

## Alternatives considered
- **Google (Gemini)**: offered in the playbook. Anthropic was chosen by me for P11; Gemini is not compared.
- **Larger local models (7–8B)**: likely too slow on this CPU to be usable. Llama 3.2 3B is the size that runs acceptably.

## Consequences
- Good: the comparison is measured on real claims, not assumed. Swapping providers is a settings change.
- Bad / accepted cost: until the comparison runs, the default model is a cost choice, not a quality one.
- Revisit if: the comparison shows no model meets the accuracy bar, or prices change on the pricing page.

## Evidence
None yet.

## In an interview
I picked candidates at three price points (a tiny hosted model, a mid-tier one and a free local one) and put them behind one interface. The choice gets made on my own labelled claims, measuring accuracy, latency and cost per claim, rather than on benchmarks.
