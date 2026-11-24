"""Anthropic provider: the official `anthropic` SDK with structured outputs.

`client.messages.parse(output_format=Model)` constrains the reply to the model's JSON schema;
the result is validated again with Pydantic here, so nothing unvalidated leaves this module.
Thinking can't be switched off on current Claude models, so extraction runs at low effort.
Errors become `LLMError` built from status code and request id only (never the SDK message).
"""

import time

import anthropic
from pydantic import BaseModel, SecretStr, ValidationError

from poneglyph.llm.pricing import cost_usd
from poneglyph.llm.provider import LLMError, StructuredResult

PROVIDER = "anthropic"
TIMEOUT_SECONDS = 60.0


class AnthropicProvider:
    def __init__(
        self,
        model: str,
        api_key: SecretStr,
        http_client: anthropic.DefaultHttpxClient | None = None,
    ) -> None:
        self._model = model
        # The key is read here and handed to the SDK; it isn't stored on this object.
        self._client = anthropic.Anthropic(
            api_key=api_key.get_secret_value(),
            max_retries=2,
            timeout=TIMEOUT_SECONDS,
            http_client=http_client,
        )

    @property
    def name(self) -> str:
        return PROVIDER

    @property
    def model(self) -> str:
        return self._model

    def __repr__(self) -> str:
        return f"AnthropicProvider(model={self._model!r})"

    def structured[T: BaseModel](
        self, system: str, user_text: str, output: type[T], max_tokens: int
    ) -> StructuredResult[T]:
        started = time.monotonic()
        try:
            message = self._client.messages.parse(
                model=self._model,
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": user_text}],
                output_format=output,
                output_config={"effort": "low"},
            )
        except anthropic.APIStatusError as exc:
            raise LLMError(PROVIDER, "api_error", exc.status_code, exc.request_id) from None
        except anthropic.APITimeoutError:
            raise LLMError(PROVIDER, "timeout") from None
        except anthropic.APIConnectionError:
            raise LLMError(PROVIDER, "connection_error") from None
        except (ValidationError, ValueError):
            # The SDK validates the reply against `output` while parsing.
            raise LLMError(PROVIDER, "invalid_output") from None
        latency_ms = int((time.monotonic() - started) * 1000)
        request_id = message._request_id

        if message.stop_reason == "refusal":
            raise LLMError(PROVIDER, "refusal", request_id=request_id)
        if message.stop_reason == "max_tokens":
            raise LLMError(PROVIDER, "max_tokens", request_id=request_id)
        parsed = message.parsed_output
        if parsed is None:
            raise LLMError(PROVIDER, "invalid_output", request_id=request_id)
        try:
            validated = output.model_validate(parsed.model_dump())
        except ValidationError:
            raise LLMError(PROVIDER, "invalid_output", request_id=request_id) from None

        tokens_in = message.usage.input_tokens
        tokens_out = message.usage.output_tokens
        return StructuredResult(
            output=validated,
            model=self._model,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=cost_usd(PROVIDER, self._model, tokens_in, tokens_out),
            latency_ms=latency_ms,
        )
