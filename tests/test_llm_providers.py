"""Anthropic, Gemini and Ollama providers against mocked HTTP servers (no network)."""

import json
from decimal import Decimal

import httpx2
import pytest

from poneglyph.config import Settings
from poneglyph.llm.factory import LLMConfigError, build_provider
from poneglyph.llm.pricing import UnknownPriceError, cost_usd
from poneglyph.llm.probe import MAX_TOKENS, SYSTEM_PROMPT, ProbeClaim
from poneglyph.llm.provider import LLMError
from tests.llm_helpers import (
    FAKE_GEMINI_KEY,
    PROBE_OUTPUT,
    anthropic_json,
    anthropic_message,
    anthropic_with,
    gemini_json,
    gemini_response,
    gemini_with,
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


def test_gemini_success_sends_schema_and_counts_thoughts() -> None:
    seen: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=gemini_response(PROBE_OUTPUT))

    result = gemini_with(handle).structured(SYSTEM_PROMPT, TEXT, ProbeClaim, MAX_TOKENS)

    assert result.output == ProbeClaim.model_validate(PROBE_OUTPUT)
    assert result.model == "gemini-3.5-flash-lite"
    assert (result.tokens_in, result.tokens_out) == (300, 100)  # 60 answer + 40 thought
    assert result.cost_usd == 0  # free tier
    [request] = seen
    assert request.url.path.endswith("/models/gemini-3.5-flash-lite:generateContent")
    assert request.headers["x-goog-api-key"] == FAKE_GEMINI_KEY
    config = json.loads(request.content)["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert config["responseJsonSchema"] == ProbeClaim.model_json_schema()
    assert config["maxOutputTokens"] == MAX_TOKENS


@pytest.mark.parametrize(
    ("body", "kind"),
    [
        (gemini_response(PROBE_OUTPUT, finish_reason="MAX_TOKENS"), "max_tokens"),
        (gemini_response(PROBE_OUTPUT, finish_reason="SAFETY"), "blocked"),
        ({"promptFeedback": {"blockReason": "SAFETY"}}, "blocked"),
        (gemini_response({}, text='{"metric": 3}'), "invalid_output"),
    ],
)
def test_gemini_bad_replies_raise_llm_error(body: dict[str, object], kind: str) -> None:
    with pytest.raises(LLMError) as caught:
        gemini_with(gemini_json(200, body)).structured(SYSTEM_PROMPT, TEXT, ProbeClaim, MAX_TOKENS)
    assert caught.value.kind == kind


@pytest.mark.parametrize("status", [400, 403, 429, 500])
def test_gemini_http_errors_keep_only_the_status(status: int) -> None:
    body = {"error": {"code": status, "message": "secret detail from server", "status": "X"}}
    with pytest.raises(LLMError) as caught:
        gemini_with(gemini_json(status, body)).structured(
            SYSTEM_PROMPT, TEXT, ProbeClaim, MAX_TOKENS
        )
    assert (caught.value.kind, caught.value.status_code) == ("api_error", status)
    assert "secret detail" not in str(caught.value)
    assert caught.value.__cause__ is None


def test_gemini_timeout_is_an_llm_error() -> None:
    def handle(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("slow", request=request)

    with pytest.raises(LLMError) as caught:
        gemini_with(handle).structured(SYSTEM_PROMPT, TEXT, ProbeClaim, MAX_TOKENS)
    assert caught.value.kind == "timeout"


def test_prices_come_from_the_table_only() -> None:
    assert cost_usd("anthropic", "claude-sonnet-5-5", 1_000_000, 0) == Decimal(2)
    assert cost_usd("anthropic", "claude-haiku-5-5", 0, 1_000_000) == Decimal("0.50")
    # Haiku 5.5 prompts over 100,000 tokens use the higher prices.
    assert cost_usd("anthropic", "claude-haiku-5-5", 200_000, 0) == Decimal("0.1")
    with pytest.raises(UnknownPriceError):
        cost_usd("anthropic", "claude-unknown", 1, 1)
    # Gemini: listed free-tier models cost $0; any other Gemini model has no price.
    assert cost_usd("gemini", "gemini-3.5-flash-lite", 1_000_000, 1_000_000) == 0
    with pytest.raises(UnknownPriceError):
        cost_usd("gemini", "gemini-4-carbon", 1, 1)


def test_factory_needs_a_gemini_key_for_live_calls() -> None:
    settings = Settings(
        database_url="postgresql+psycopg://unused@127.0.0.1:1/unused",
        llm_provider="gemini",
        llm_model="gemini-3.5-flash-lite",
        gemini_api_key=None,
    )
    with pytest.raises(LLMConfigError, match="GEMINI_API_KEY"):
        build_provider(settings)
