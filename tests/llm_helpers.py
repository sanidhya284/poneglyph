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
from poneglyph.llm.gemini_provider import GeminiProvider
from poneglyph.llm.ollama_provider import OllamaProvider
from poneglyph.llm.probe import ProbeClaim
from poneglyph.llm.provider import StructuredResult

FAKE_KEY = "sk-ant-test-THIS-IS-A-FAKE-KEY-0123456789"
# Gemini keys are "AIza" plus 35 characters; this one is made up.
FAKE_GEMINI_KEY = "AIza" + "TestFakeKey_ThisIsNotReal-012345678"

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


def gemini_response(
    output: dict[str, Any], finish_reason: str = "STOP", text: str | None = None
) -> dict[str, Any]:
    """A generateContent reply body, in the REST API's camelCase shape."""
    return {
        "candidates": [
            {
                "content": {
                    "parts": [{"text": text if text is not None else json.dumps(output)}],
                    "role": "model",
                },
                "finishReason": finish_reason,
            }
        ],
        "usageMetadata": {
            "promptTokenCount": 300,
            "candidatesTokenCount": 60,
            "thoughtsTokenCount": 40,
            "totalTokenCount": 400,
        },
        "modelVersion": "gemini-3.5-flash-lite",
        "responseId": "resp_test",
    }


def gemini_with(handler: Handler, model: str = "gemini-3.5-flash-lite") -> GeminiProvider:
    """A GeminiProvider whose HTTP requests go to `handler`, never the network."""
    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    return GeminiProvider(model, SecretStr(FAKE_GEMINI_KEY), http_client=client)


def gemini_json(status: int, body: dict[str, Any]) -> Handler:
    def handle(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(status, json=body)

    return handle
