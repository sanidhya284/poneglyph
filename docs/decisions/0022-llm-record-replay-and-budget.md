# 0022. LLM calls: hash-keyed cassettes that never fall through, and a database spend ledger

- Status: Accepted
- Date: 2026-11-23
- Prompt: P11

## Context
Tests and CI must never call a model, because that costs money and isn't deterministic. The API key must never reach logs, cassettes, errors or the devlog. Spend must stay under $0.50 per day (`LLM_DAILY_BUDGET_USD`) and, on a hosted provider, under $5/month (its dashboard limit). `query_log` (ADR 0010) records user requests only, so eval runs and wiring checks would be invisible to a budget computed from it.

## Decision
- **Record/replay at the provider interface** (`poneglyph/llm/record_replay.py`), not at the HTTP layer.
  - **The cassette key** is a SHA-256 of: provider, model, prompt version, the system prompt's hash, the output schema's hash, `max_tokens`, and the user text's hash.
  - **A cassette stores** the validated output, tokens, cost and latency. It stores hashes, never the user text, never headers.
  - **Modes:** `replay` (the default), `record` and `live`.
  - **Replay never falls through to a live call.** A missing cassette is an error, and replay builds no provider object, so it needs no key.
  - Tests also block every non-loopback socket.
- **A `llm_calls` ledger table** (migration 0005). Every billed call (record or live) writes provider, model, purpose, tokens, cost and latency; it stores no claim text or hash.
  - **The budget guard** sums today's spend (UTC day, the day Anthropic bills by), adds a worst-case estimate for the next call (input at 2 characters per token plus 1,000 tokens of overhead, and all of `max_tokens` as output), and refuses if the total passes the cap.
- **The key** is a `SecretStr` in Settings. The Anthropic provider is the only reader. `LLMError` is built from status code and request id only, never from the SDK's message text, and it doesn't chain the SDK exception.

## Alternatives considered
- **VCR-style HTTP recording** (record raw requests and responses): it records request headers, so the key could end up in a cassette and must then be scrubbed. It's also tied to the SDK's wire format.
- **Sum `query_log.cost_usd` for the budget**: it misses eval and wiring calls, which are most of the spend before launch.
- **A JSON ledger file**: simple, but not shared between the API container and the CLI, and not safe with two writers.
- **Replay falls back to live on a miss**: convenient, but one changed prompt would make `make test` silently spend money.

## Consequences
- Good:
  - `make test` and CI are free and deterministic.
  - Cassettes can be committed safely.
  - Every dollar spent is attributable to a model and a purpose.
- Bad / accepted cost:
  - Changing a prompt, schema or model invalidates its cassettes, which must be re-recorded (a billed run).
  - Two calls started at the same moment could both pass the guard. The worst case is two calls' estimates over the cap, and on a hosted provider its dashboard limit still holds.
- Revisit if: concurrent eval workers are added (then the check and the write need a lock), or cassettes become too many to review.

## Evidence
None yet. Behaviour is covered by `tests/test_llm_record_replay.py`, `tests/test_llm_budget.py` and `tests/test_llm_key_hygiene.py`.

## In an interview
Tests replay saved model answers keyed by a hash of the whole request, and a missing answer is a failure, never a silent paid call. Every real call goes through a guard that checks today's spend in the database before calling. The key lives in one masked setting that nothing logs or writes.
