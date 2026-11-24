"""Test-only LLM helpers: a deterministic fake provider and mocked HTTP servers."""

import json
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import anthropic
import httpx
import httpx2
from pydantic import BaseModel, SecretStr

from poneglyph.llm.anthropic_provider import AnthropicProvider
from poneglyph.llm.cloudflare_provider import CloudflareProvider
from poneglyph.llm.ollama_provider import OllamaProvider
from poneglyph.llm.probe import ProbeClaim
from poneglyph.llm.provider import StructuredResult

FAKE_KEY = "sk-ant-test-THIS-IS-A-FAKE-KEY-0123456789"
# Made up: a Cloudflare API token and account id with no meaning anywhere.
FAKE_CF_TOKEN = "fake-cloudflare-token-" + "0123456789abcdefghijklmnopqrstu"
FAKE_CF_ACCOUNT = "0" * 32
CF_MODEL = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"

PROBE_OUTPUT = {
    "metric": "unemployment rate",
    "place": "Kerala",
    "period": "2025",
    "value": "7",
    "unit": "percent",
}


class FakeProvider:
    """Deterministic and offline. Counts calls so tests can prove replay didn't call it."""

    def __init__(self, name: str = "fake", model: str = "fake-model") -> None:
        self._name = name
        self._model = model
        self.calls = 0

    @property
    def name(self) -> str:
        return self._name

    @property
    def model(self) -> str:
        return self._model

    def structured[T: BaseModel](
        self, system: str, user_text: str, output: type[T], max_tokens: int
    ) -> StructuredResult[T]:
        self.calls += 1
        assert output is ProbeClaim
        parsed = output.model_validate(
            {
                "metric": "m",
                "place": user_text.split()[0],
                "period": None,
                "value": None,
                "unit": None,
            }
        )
        return StructuredResult(
            output=parsed,
            model=self._model,
            tokens_in=len(user_text),
            tokens_out=10,
            cost_usd=Decimal("0.000123"),
            latency_ms=5,
        )


def anthropic_message(
    output: dict[str, Any], stop_reason: str = "end_turn", text: str | None = None
) -> dict[str, Any]:
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": "claude-haiku-5-5",
        "content": [{"type": "text", "text": text if text is not None else json.dumps(output)}],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 400, "output_tokens": 100},
    }


Handler = Callable[[httpx2.Request], httpx2.Response]


def anthropic_with(handler: Handler, model: str = "claude-haiku-5-5") -> AnthropicProvider:
    """An AnthropicProvider whose HTTP requests go to `handler`, never the network."""
    client = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler))
    return AnthropicProvider(model, SecretStr(FAKE_KEY), http_client=client)


def anthropic_json(status: int, body: dict[str, Any]) -> Handler:
    def handle(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(status, json=body, headers={"request-id": "req_test123"})

    return handle


def ollama_with(status: int, body: dict[str, Any]) -> OllamaProvider:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=body)

    return OllamaProvider("llama3.2:3b", "http://127.0.0.1:11434", httpx.MockTransport(handle))


def ollama_chat(content: str, done_reason: str = "stop") -> dict[str, Any]:
    return {
        "model": "llama3.2:3b",
        "created_at": "2026-11-23T00:00:00Z",
        "message": {"role": "assistant", "content": content},
        "done": True,
        "done_reason": done_reason,
        "prompt_eval_count": 210,
        "eval_count": 40,
    }


def cloudflare_result(
    response: object, usage: dict[str, int] | None = None, success: bool = True
) -> dict[str, Any]:
    """A Workers AI `ai/run` reply envelope. `response` may be a dict or a JSON string."""
    result: dict[str, Any] = {"response": response}
    if usage is not None:
        result["usage"] = usage
    return {"result": result, "success": success, "errors": [], "messages": []}


def cloudflare_with(handler: Callable[[httpx.Request], httpx.Response]) -> CloudflareProvider:
    """A CloudflareProvider whose HTTP requests go to `handler`, never the network."""
    return CloudflareProvider(
        CF_MODEL, FAKE_CF_ACCOUNT, SecretStr(FAKE_CF_TOKEN), httpx.MockTransport(handler)
    )


def cloudflare_json(status: int, body: dict[str, Any]) -> Callable[[httpx.Request], httpx.Response]:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=body)

    return handle
