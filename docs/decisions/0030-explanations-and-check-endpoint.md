# 0030. Explanations from canonical values only; LLM only for verdicts with rows; a response cache in the database

- Status: Accepted
- Date: 2026-11-25
- Prompt: P17

## Context
- **What the explanation step must do:** rule 1 gives the LLM a second job, writing the explanation from retrieved rows. Rule 3 and ADR 0004 require every number in it to be in the evidence.
- **The injection risk:** ADR 0009 keeps pasted text inside the fixed extraction call (rule 8). But the extractor's free-text fields (metric, place, period) are copied from that same untrusted text, so they're untrusted too.
- **The cost:** output tokens set Cloudflare's neuron capacity (ADR 0024: about 136 claims a day with a 150-token explanation, estimated).
- **Repeats:** the same claim tends to be checked repeatedly. Its answer must change when the prompts or the stored data change.

## Decision
- **The explanation model's input is canonical values only.** That means the indicator's name from the data's own label, the geography name and period label from the stored row, the dimension values, and the claimed number, unit, hedge and comparison as enums or Decimals. It also gets the engine's verdict, reason, rule and matched definition, and the labelled evidence numbers. **It never receives the pasted text or any extracted free-text field.** That's the second half of the injection defence (ADR 0009): untrusted text reaches only the extraction model, whose output is schema-validated, and never the explanation model. Tested with a provider spy and a poisoned extraction.
- **Only verdicts with rows get an LLM explanation:** SUPPORTED, CONTRADICTED and MISLEADING. NOT_VERIFIABLE, NEEDS_CLARIFICATION and OUT_OF_SCOPE get fixed templates: no call, no neurons.
  - **Prompt:** `explain-v1`, 2–3 sentences, `EXPLAIN_MAX_TOKENS=120`.
  - **Output:** a schema-validated `{explanation}`, with one retry on invalid output.
- **The evidence set is built by code:** each used row's value, period and definition numbers, report table and page; the claimed number; and derived values, namely |claimed − published| and the gap between two rows. `verify_numbers` compares numbers as numbers (17 = 17.0, 1,000 = 1000, Indian grouping, ranges).
- **Falling back to the template:** the LLM text is replaced when the output is invalid twice, the text is empty, a number isn't in the evidence, or it uses another verdict's word. Every reason code has a template, and every template passes `verify_numbers` (tested).
- **`POST /check`** runs: input cap (422) → cache → extract → match → `rows_for` → decide → explain → citations → `query_log` → cache.
  - **Citations:** publisher, title, URL, release label, report table and page, period, place, definition and value.
  - **`understood_as` holds canonical values only.**
  - **Errors:** LLM or replay errors give 503 `llm_unavailable`, and an exhausted budget gives 503 `daily_limit_reached`. Both are logged, and neither is cached.
- **What's stored, next to rule 9:**
  - `query_log` stores the claim's SHA-256 only;
  - the response and the cached JSON hold no pasted text and no extracted free-text field (tested with a poisoned extraction);
  - so nothing a user typed is stored anywhere.
- **Response cache:** a database table, `response_cache` (migration 0009). The key is sha256 of the claim hash, the extraction and explanation prompt versions, the provider and model, and a data fingerprint (max observation id plus the source count), so a new ingest or revision changes it. A cache hit still logs a `query_log` row.

## Alternatives considered
- **Pass the extracted fields, or the pasted text, to the explanation model:** better wording, but it puts untrusted text into a second prompt, and rule 8 forbids that.
- **An LLM explanation for every outcome:** more neurons for answers a template says just as well (a question, "not in the stored sources").
- **A cache in process memory:** emptied on restart, and not shared between API workers.
- **A cache keyed by the claim hash only:** a data revision or prompt change would serve stale answers.

## Consequences
- Good:
  - No untrusted text reaches the explanation model, the logs, or the cache.
  - Every number shown is traceable to a stored row, the claim, or a code-derived difference.
  - Questions and NOT_VERIFIABLE answers cost nothing.
- Bad / accepted cost:
  - Explanations are blander without the claim's wording.
  - A strict verdict-word check can discard a reasonable LLM explanation (e.g. "not supported" in a CONTRADICTED explanation), falling back to the template.
  - The local 3B model fails the extraction schema on these inputs, so local `/check` mostly returns clarification questions (devlog P17).
- Revisit if: template fallbacks are frequent in the eval, or the cache grows large enough to need expiry.

## Evidence
None yet (no eval report).

## In an interview
The explanation model only ever sees values from my own database and the engine's decision, never what the user typed, so a prompt injection in the claim can't reach it. Every number it writes is checked against the evidence, with a template as the fallback. Answers are cached by the claim's hash plus a fingerprint of the data, so a new data release can't serve a stale verdict.
