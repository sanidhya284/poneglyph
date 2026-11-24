# 0026. Cassettes also record invalid-output failures, so retries replay deterministically

- Status: Accepted
- Date: 2026-11-25
- Prompt: P12

## Context
- **What ADR 0022 records:** cassettes hold successful replies only, and replay never falls through to a live call. That ADR stays Accepted; this one extends it.
- **What the extractor now does** (ADR 0025): it retries once on `invalid_output`, then returns needs clarification. A reply that fails schema validation is a property of the input, the prompt and the model, not a transient fault.
- **The gap:** without a record of that failure, replay hits `CassetteMissingError` exactly where the live run took the retry path. `make test` and eval reruns couldn't reproduce a run that had a failure.

## Decision
- **In record mode,** an `LLMError` of kind `invalid_output` writes a cassette with the request key fields and `error_kind: "invalid_output"`, and no output.
- **Replay** of such a cassette re-raises `LLMError(kind="invalid_output")`, so the extractor takes the same retry path and reaches the same result.
- **Only `invalid_output` is recorded** (`RECORDED_FAILURE_KINDS`). Timeouts, connection errors, rate or daily limits and unknown models are about the moment, not the input, so they're never recorded.
- **The ledger is unchanged:** a failed live call still records its worst-case cost and neurons (P11b).

## Alternatives considered
- **Success-only cassettes (ADR 0022 as it was):** reruns of any claim whose extraction failed at record time fail with missing cassettes, so the eval can't be replayed.
- **Recording the raw invalid reply text:** that's more to inspect, but it stores unvalidated model output, which ADR 0022 avoids on purpose. The kind alone reproduces the behaviour.

## Consequences
- Good: every recorded run replays exactly, including the retry and needs-clarification path (`tests/test_extract_llm.py`).
- Bad / accepted cost: a failure cassette pins a failure. A prompt or model change produces new keys anyway, so that's re-recorded like any other cassette.
- Revisit if: another error kind turns out to be a stable property of the input.

## Evidence
None yet.

## In an interview
Recorded tests have to replay failures too, or they only prove the happy path. I record "this input made the model produce invalid output" as a cassette, but never transient errors, so the retry logic is exercised offline with the same result every time.
