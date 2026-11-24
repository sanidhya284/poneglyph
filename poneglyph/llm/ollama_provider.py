"""Ollama provider: the official `ollama` client with JSON-schema structured outputs.

`format=<JSON schema>` makes Ollama constrain the reply to the schema; the reply is then
validated with Pydantic. Local models cost nothing. Errors become `LLMError` with the HTTP
status only.
"""

import time
from decimal import Decimal

import httpx
import ollama
from pydantic import BaseModel, ValidationError

from poneglyph.llm.provider import LLMError, StructuredResult

PROVIDER = "ollama"
TIMEOUT_SECONDS = 300.0  # CPU-only inference on the dev Mac is slow


class OllamaProvider:
    def __init__(self, model: str, host: str, transport: httpx.BaseTransport | None = None) -> None:
        self._model = model
        if transport is None:
            self._client = ollama.Client(host=host, timeout=TIMEOUT_SECONDS)
        else:
            self._client = ollama.Client(host=host, timeout=TIMEOUT_SECONDS, transport=transport)

    @property
    def name(self) -> str:
        return PROVIDER

    @property
    def model(self) -> str:
        return self._model

    def __repr__(self) -> str:
        return f"OllamaProvider(model={self._model!r})"

    def structured[T: BaseModel](
        self, system: str, user_text: str, output: type[T], max_tokens: int
    ) -> StructuredResult[T]:
        started = time.monotonic()
        try:
            response = self._client.chat(
                model=self._model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user_text},
                ],
                format=output.model_json_schema(),
                options={"temperature": 0, "num_predict": max_tokens},
            )
        except ollama.ResponseError as exc:
            raise LLMError(PROVIDER, "api_error", exc.status_code) from None
        except httpx.TimeoutException:
            raise LLMError(PROVIDER, "timeout") from None
        except httpx.HTTPError:
            raise LLMError(PROVIDER, "connection_error") from None
        latency_ms = int((time.monotonic() - started) * 1000)

        if response.done_reason == "length":
            raise LLMError(PROVIDER, "max_tokens")
        try:
            validated = output.model_validate_json(response.message.content or "")
        except ValidationError:
            raise LLMError(PROVIDER, "invalid_output") from None
        return StructuredResult(
            output=validated,
            model=self._model,
            tokens_in=response.prompt_eval_count or 0,
            tokens_out=response.eval_count or 0,
            cost_usd=Decimal(0),
            latency_ms=latency_ms,
        )
