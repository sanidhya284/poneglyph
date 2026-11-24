"""Gemini provider: the official `google-genai` SDK with JSON-schema structured output.

`response_mime_type="application/json"` plus `response_json_schema=<the Pydantic model's JSON
schema>` makes Gemini constrain the reply to the schema; the reply is then validated with
Pydantic here, so nothing unvalidated leaves this module.

- The key comes from `GEMINI_API_KEY` (a SecretStr in Settings). It is handed to the SDK, which
  sends it in the `x-goog-api-key` header; it isn't stored on this object.
- The SDK's own retries are off by default and left off: the budget guard sees every attempt.
- No thinking config is set: which thinking levels a model accepts is model-dependent, so the
  model's default is used. Thought tokens are billed as output and counted in `tokens_out`.
- Errors become `LLMError` built from the HTTP status code only (never the SDK message).
- A reply stopped for a reason other than STOP (safety, blocklist, recitation...) is
  `blocked`; MAX_TOKENS is `max_tokens`.
"""

import time

import httpx2
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, SecretStr, ValidationError

from poneglyph.llm.pricing import cost_usd
from poneglyph.llm.provider import LLMError, StructuredResult

PROVIDER = "gemini"
TIMEOUT_MS = 60_000


class GeminiProvider:
    def __init__(
        self,
        model: str,
        api_key: SecretStr,
        http_client: httpx2.Client | None = None,
    ) -> None:
        self._model = model
        options = types.HttpOptions(timeout=TIMEOUT_MS)
        if http_client is not None:
            options = types.HttpOptions(timeout=TIMEOUT_MS, httpx_client=http_client)
        # The key is read here and handed to the SDK; it isn't stored on this object.
        self._client = genai.Client(api_key=api_key.get_secret_value(), http_options=options)

    @property
    def name(self) -> str:
        return PROVIDER

    @property
    def model(self) -> str:
        return self._model

    def __repr__(self) -> str:
        return f"GeminiProvider(model={self._model!r})"

    def structured[T: BaseModel](
        self, system: str, user_text: str, output: type[T], max_tokens: int
    ) -> StructuredResult[T]:
        config = types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_json_schema=output.model_json_schema(),
            max_output_tokens=max_tokens,
            temperature=0,
        )
        started = time.monotonic()
        try:
            response = self._client.models.generate_content(
                model=self._model, contents=user_text, config=config
            )
        except errors.APIError as exc:
            status = exc.code if isinstance(exc.code, int) else None
            raise LLMError(PROVIDER, "api_error", status) from None
        except httpx2.TimeoutException:
            raise LLMError(PROVIDER, "timeout") from None
        except httpx2.HTTPError:
            raise LLMError(PROVIDER, "connection_error") from None
        latency_ms = int((time.monotonic() - started) * 1000)

        if not response.candidates:
            # The prompt itself was blocked (prompt_feedback.block_reason): no candidate.
            raise LLMError(PROVIDER, "blocked")
        finish = response.candidates[0].finish_reason
        if finish == types.FinishReason.MAX_TOKENS:
            raise LLMError(PROVIDER, "max_tokens")
        if finish is not None and finish != types.FinishReason.STOP:
            raise LLMError(PROVIDER, "blocked")
        try:
            validated = output.model_validate_json(response.text or "")
        except ValidationError:
            raise LLMError(PROVIDER, "invalid_output") from None

        usage = response.usage_metadata
        tokens_in = (usage.prompt_token_count or 0) if usage else 0
        tokens_out = 0
        if usage is not None:
            tokens_out = (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)
        return StructuredResult(
            output=validated,
            model=self._model,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=cost_usd(PROVIDER, self._model, tokens_in, tokens_out),
            latency_ms=latency_ms,
        )
