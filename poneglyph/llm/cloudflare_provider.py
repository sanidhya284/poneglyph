"""Cloudflare Workers AI provider: the REST `ai/run` endpoint with JSON-schema output (ADR 0024).

POST https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model}
with `Authorization: Bearer <token>` and a body of `messages`, `max_tokens`, `temperature` and
`response_format: {"type": "json_schema", "json_schema": <schema>}` (Workers AI "JSON Mode").
Plain `httpx` is used: it is one endpoint, so no Cloudflare SDK is added.

- The reply's `result.response` may be already-parsed JSON (a dict) or a string; either way it
  is validated again with Pydantic here, so nothing unvalidated leaves this module.
- Token counts come from `result.usage` (`prompt_tokens`, `completion_tokens`). If a reply has
  no usage, both counts are 0 and the budget guard records its worst-case neuron estimate.
- Errors become `LLMError` built from the HTTP status only, never Cloudflare's message text:
  - 429: `limit_reached` (the daily free neurons are used up, or the rate limit was hit);
  - Cloudflare error code 7000 ("no route", returned for a model id that doesn't exist):
    `model_unavailable`;
  - JSON Mode could not satisfy the schema: `invalid_output`;
  - any other failure: `api_error`, `timeout` or `connection_error`.
- The token is only placed in the client's Authorization header; it isn't stored on this
  object and `repr` shows only the model.
"""

import time
from typing import Any

import httpx
from pydantic import BaseModel, SecretStr, ValidationError

from poneglyph.llm.pricing import cost_usd
from poneglyph.llm.provider import LLMError, StructuredResult

PROVIDER = "cloudflare"
API_BASE = "https://api.cloudflare.com/client/v4"
TIMEOUT_SECONDS = 60.0
# Cloudflare's error code for a URI with no route, which is what an unknown model id returns
# (observed 2026-11-24 with a made-up model id; that call ran no inference).
NO_ROUTE_ERROR_CODE = 7000
# Workers AI's message when JSON Mode can't satisfy the schema (json-mode docs). Matched only,
# never copied into an error.
JSON_MODE_FAILED = "JSON Mode couldn't be met"


def error_codes(body: Any) -> list[int]:
    """Cloudflare's numeric error codes from a response envelope (empty if none)."""
    if not isinstance(body, dict):
        return []
    codes: list[int] = []
    for error in body.get("errors") or []:
        if isinstance(error, dict) and isinstance(error.get("code"), int):
            codes.append(error["code"])
    return codes


def mentions_json_mode_failure(body: Any) -> bool:
    if not isinstance(body, dict):
        return False
    return any(
        isinstance(error, dict) and JSON_MODE_FAILED in str(error.get("message", ""))
        for error in body.get("errors") or []
    )


class CloudflareProvider:
    def __init__(
        self,
        model: str,
        account_id: str,
        api_token: SecretStr,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._model = model
        self._url = f"{API_BASE}/accounts/{account_id}/ai/run/{model}"
        # The token is read here and goes only into the client's default headers.
        headers = {"Authorization": f"Bearer {api_token.get_secret_value()}"}
        if transport is None:
            self._client = httpx.Client(headers=headers, timeout=TIMEOUT_SECONDS)
        else:
            self._client = httpx.Client(
                headers=headers, timeout=TIMEOUT_SECONDS, transport=transport
            )

    @property
    def name(self) -> str:
        return PROVIDER

    @property
    def model(self) -> str:
        return self._model

    def __repr__(self) -> str:
        return f"CloudflareProvider(model={self._model!r})"

    def structured[T: BaseModel](
        self, system: str, user_text: str, output: type[T], max_tokens: int
    ) -> StructuredResult[T]:
        body = {
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user_text},
            ],
            "max_tokens": max_tokens,
            "temperature": 0,
            "response_format": {
                "type": "json_schema",
                "json_schema": output.model_json_schema(),
            },
        }
        started = time.monotonic()
        try:
            response = self._client.post(self._url, json=body)
        except httpx.TimeoutException:
            raise LLMError(PROVIDER, "timeout") from None
        except httpx.HTTPError:
            raise LLMError(PROVIDER, "connection_error") from None
        latency_ms = int((time.monotonic() - started) * 1000)

        try:
            envelope: Any = response.json()
        except ValueError:
            envelope = None
        status = response.status_code
        if status == 429:
            raise LLMError(PROVIDER, "limit_reached", status)
        if mentions_json_mode_failure(envelope):
            raise LLMError(PROVIDER, "invalid_output", status)
        if NO_ROUTE_ERROR_CODE in error_codes(envelope):
            raise LLMError(PROVIDER, "model_unavailable", status)
        if status >= 400 or not isinstance(envelope, dict) or envelope.get("success") is False:
            raise LLMError(PROVIDER, "api_error", status)

        result = envelope.get("result")
        if not isinstance(result, dict):
            raise LLMError(PROVIDER, "invalid_output", status)
        validated = self._validate(output, result.get("response"), status)

        usage = result.get("usage")
        tokens_in = 0
        tokens_out = 0
        if isinstance(usage, dict):
            tokens_in = int(usage.get("prompt_tokens") or 0)
            tokens_out = int(usage.get("completion_tokens") or 0)
        return StructuredResult(
            output=validated,
            model=self._model,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=cost_usd(PROVIDER, self._model, tokens_in, tokens_out),
            latency_ms=latency_ms,
        )

    @staticmethod
    def _validate[T: BaseModel](output: type[T], response: Any, status: int) -> T:
        """`response` is parsed JSON (a dict) or a JSON string; anything else is invalid."""
        try:
            if isinstance(response, dict):
                return output.model_validate(response)
            if isinstance(response, str):
                return output.model_validate_json(response)
        except ValidationError:
            raise LLMError(PROVIDER, "invalid_output", status) from None
        raise LLMError(PROVIDER, "invalid_output", status)
