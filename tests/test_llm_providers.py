"""Anthropic and Ollama providers against mocked HTTP servers (no network)."""

import json
from decimal import Decimal

import httpx2
import pytest

from poneglyph.llm.pricing import UnknownPriceError, cost_usd
from poneglyph.llm.probe import MAX_TOKENS, SYSTEM_PROMPT, ProbeClaim
from poneglyph.llm.provider import LLMError
from tests.llm_helpers import (
    PROBE_OUTPUT,
    anthropic_json,
    anthropic_message,
    anthropic_with,
    ollama_chat,
    ollama_with,
)

TEXT = "A post says the unemployment rate in Kerala was 7 percent in 2025."


def test_anthropic_success_parses_and_prices() -> None:
    seen: list[dict[str, object]] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        seen.append(json.loads(request.content))
        return httpx2.Response(200, json=anthropic_message(PROBE_OUTPUT))

    result = anthropic_with(handle).structured(SYSTEM_PROMPT, TEXT, ProbeClaim, MAX_TOKENS)

    assert result.output == ProbeClaim.model_validate(PROBE_OUTPUT)
    assert (result.tokens_in, result.tokens_out) == (400, 100)
    # 400 x $0.10/M + 100 x $0.50/M
    assert result.cost_usd == Decimal("0.00009")
    body = seen[0]
    assert body["model"] == "claude-haiku-5-5"
    assert body["system"] == SYSTEM_PROMPT
    assert body["messages"] == [{"role": "user", "content": TEXT}]  # text only as user content
    assert body["output_config"]["format"]["type"] == "json_schema"  # type: ignore[index]
    assert "tools" not in body


@pytest.mark.parametrize(
    ("message", "kind"),
    [
        (anthropic_message(PROBE_OUTPUT, stop_reason="refusal"), "refusal"),
        (anthropic_message(PROBE_OUTPUT, stop_reason="max_tokens"), "max_tokens"),
        (anthropic_message({}, text='{"metric": 3}'), "invalid_output"),
    ],
)
def test_anthropic_bad_replies_raise_llm_error(message: dict[str, object], kind: str) -> None:
    provider = anthropic_with(anthropic_json(200, message))
    with pytest.raises(LLMError) as caught:
        provider.structured(SYSTEM_PROMPT, TEXT, ProbeClaim, MAX_TOKENS)
    assert caught.value.kind == kind


@pytest.mark.parametrize("status", [401, 400])
def test_anthropic_http_errors_keep_only_status_and_request_id(status: int) -> None:
    body = {"type": "error", "error": {"type": "x", "message": "secret detail from server"}}
    provider = anthropic_with(anthropic_json(status, body))
    with pytest.raises(LLMError) as caught:
        provider.structured(SYSTEM_PROMPT, TEXT, ProbeClaim, MAX_TOKENS)
    assert caught.value.status_code == status
    assert caught.value.request_id == "req_test123"
    assert "secret detail" not in str(caught.value)
    assert caught.value.__cause__ is None  # SDK exception not chained


def test_ollama_success_is_free() -> None:
    provider = ollama_with(200, ollama_chat(json.dumps(PROBE_OUTPUT)))
    result = provider.structured(SYSTEM_PROMPT, TEXT, ProbeClaim, MAX_TOKENS)
    assert result.output == ProbeClaim.model_validate(PROBE_OUTPUT)
    assert (result.tokens_in, result.tokens_out, result.cost_usd) == (210, 40, Decimal(0))


@pytest.mark.parametrize(
    ("status", "body", "kind"),
    [
        (200, ollama_chat('{"metric": "x"}'), "invalid_output"),
        (200, ollama_chat("{", done_reason="length"), "max_tokens"),
        (404, {"error": "model 'llama3.2:3b' not found"}, "api_error"),
    ],
)
def test_ollama_failures_raise_llm_error(status: int, body: dict[str, object], kind: str) -> None:
    with pytest.raises(LLMError) as caught:
        ollama_with(status, body).structured(SYSTEM_PROMPT, TEXT, ProbeClaim, MAX_TOKENS)
    assert caught.value.kind == kind


def test_prices_come_from_the_table_only() -> None:
    assert cost_usd("anthropic", "claude-sonnet-5-5", 1_000_000, 0) == Decimal(2)
    assert cost_usd("anthropic", "claude-haiku-5-5", 0, 1_000_000) == Decimal("0.50")
    # Haiku 5.5 prompts over 100,000 tokens use the higher prices.
    assert cost_usd("anthropic", "claude-haiku-5-5", 200_000, 0) == Decimal("0.1")
    with pytest.raises(UnknownPriceError):
        cost_usd("anthropic", "claude-unknown", 1, 1)
