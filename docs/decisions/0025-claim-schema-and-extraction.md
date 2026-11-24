# 0025. Claim schema and LLM extraction: strict numbers, quoted input, one retry, never default

- Status: Accepted
- Date: 2026-11-25
- Prompt: P12

## Context
- **What the LLM is for:** it extracts a pasted claim into a schema (rule 1). Everything downstream (matching, verdicts, misleading rules) reads those fields, so a wrong or invented field becomes a wrong verdict.
- **Constraints:**
  - Missing fields → needs clarification, never a guess (rule 5, ADR 0012).
  - Pasted text is untrusted (rule 8).
  - Field names match the eval claim files (ADR 0012).
- **The P11b lesson:** with Pydantic's default `Decimal` schema (number or string), a 70B model returned `"value": "7 percent"` (devlog P11b, design note for P12).
- **What PLFS publishes:** only percentages (`docs/datasets/plfs.md`, "Tables used"). Claims also state changes in points and absolute counts, which the GUIDE's `unit_mix` slot needs.

## Decision
- **Schema** (`poneglyph/extract/claim.py`, `extra="forbid"`, no verdict field):
  - `metric`, `place`, `period`, `baseline_period` as written;
  - `comparison` (enum);
  - `value`: number-only in the JSON schema, an exact `Decimal` in Python;
  - `unit` enum: `percent | percentage_points | count | other`;
  - `approximate: bool`, for "about", "nearly" and so on; the verdict engine uses it for rounding tolerance;
  - the four PLFS dimensions, each nullable: null means unstated (ADR 0017/0018);
  - `out_of_scope: bool` (ADR 0005);
  - `needs_clarification` with a `clarification_reason`.
  - Every bool is required: nothing has a default.
  - A test walks the generated schema and fails if any numeric field allows `"string"`.
- **Eval files match:** `expected_fields` uses the same `unit` enum and requires `approximate` and `out_of_scope`.
- **Extraction** (`poneglyph/extract/llm_extractor.py`, prompt version `extract-v1`):
  - **The length cap comes first:** past `MAX_CLAIM_CHARS` (500), the result is needs clarification (`too_long`) with no call.
  - **Fixed system prompt.** The claim goes only into the user message, after a fixed lead-in, as one `json.dumps`-quoted string.
  - **Output cap:** `max_tokens` 300 (`EXTRACT_MAX_TOKENS`). A Claim's JSON is well under 200 tokens, and a small cap shrinks the budget guard's worst-case reservation.
  - **One retry on invalid output,** with a fixed note appended to the system prompt, so the retry has its own cassette key. A second failure gives needs clarification (`extraction_failed`).
  - **Post-check in code:** a missing metric, place or period gives needs clarification with that reason. Code never fills in or defaults a field. Out-of-scope claims are left alone, because they get a fixed response, not a question.
- **Same interface for every extractor:** `Extractor` (`name`, `extract(text) -> Claim`), so the rules baseline (P13) and future providers are swappable in the eval.

## Alternatives considered
- **Free-text `unit` ("as written"):** it can't be compared or acted on, and it invites "%"/"percent"/"per cent" drift between extraction and eval files.
- **A `unit` enum of `percent` only (or plus `other`):** it loses change-in-points and absolute-count claims, which the CONTRADICTED `unit_mix` slot needs.
- **Putting the claim in the system prompt, or in a template without quoting:** that makes injection easier, because the text could close a quote or pose as a turn.
- **Retrying until valid, or never retrying:** unbounded retries cost money and can loop. With no retry, a one-off formatting slip becomes a needs clarification.
- **Defaulting missing dimensions or fields in code:** that's forbidden by rule 5. Defaults for unstated dimensions belong to the verdict engine (ADR 0017), where they are explicit.

## Consequences
- Good:
  - A number can't arrive as text.
  - The model can't add a verdict.
  - Missing fields always surface as a question.
  - Injection attempts are tested on both providers (`tests/test_extract_injection.py`).
- Bad / accepted cost:
  - A small local model often fails the schema twice and returns `extraction_failed`.
  - A model may copy vague words ("there", "a lot") into `place` or `metric`, which the post-check can't catch. On the 3 synthetic examples, `llama3.2:3b` did exactly that, so matching (P14+) must treat an unresolvable place as needs clarification.
  - The prompt is long (about 35 neurons per call on Cloudflare in the injection recordings).
- Revisit if: P12's accuracy run on the dev claims shows a field below the bar, or the prompt needs a new version.

## Evidence
None yet: the accuracy run waits for the dev claims. The synthetic check (3 invented examples) is in the devlog, P12; it isn't an eval report.

## In an interview
The model only fills a strict schema with no verdict field. Numbers can't be strings, the claim is passed as quoted data, a failed parse gets exactly one retry, and anything missing becomes a question rather than a default. I test five injection attempts against two different models from recorded responses.
