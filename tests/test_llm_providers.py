"""Anthropic, Cloudflare and Ollama providers against mocked HTTP servers (no network)."""

import json
from decimal import Decimal

import httpx
import httpx2
import pytest

from poneglyph.config import Settings
from poneglyph.llm.factory import LLMConfigError, build_provider
from poneglyph.llm.pricing import UnknownPriceError, cost_usd, neurons_for
from poneglyph.llm.probe import MAX_TOKENS, SYSTEM_PROMPT, ProbeClaim
from poneglyph.llm.provider import LLMError
from tests.llm_helpers import (
    CF_MODEL,
    FAKE_CF_ACCOUNT,
    FAKE_CF_TOKEN,
    PROBE_OUTPUT,
    anthropic_json,
    anthropic_message,
    anthropic_with,
    cloudflare_json,
    cloudflare_result,
    cloudflare_with,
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


@pytest.mark.parametrize(
    "response", [PROBE_OUTPUT, json.dumps(PROBE_OUTPUT)], ids=["parsed-object", "json-string"]
)
def test_cloudflare_success_sends_json_schema_and_reads_usage(response: object) -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        usage = {"prompt_tokens": 300, "completion_tokens": 50, "total_tokens": 350}
        return httpx.Response(200, json=cloudflare_result(response, usage))

    result = cloudflare_with(handle).structured(SYSTEM_PROMPT, TEXT, ProbeClaim, MAX_TOKENS)

    assert result.output == ProbeClaim.model_validate(PROBE_OUTPUT)
    assert (result.tokens_in, result.tokens_out) == (300, 50)
    assert result.cost_usd == 0  # free plan: metered in neurons, not dollars
    [request] = seen
    assert str(request.url) == (
        f"https://api.cloudflare.com/client/v4/accounts/{FAKE_CF_ACCOUNT}/ai/run/{CF_MODEL}"
    )
    assert request.headers["authorization"] == f"Bearer {FAKE_CF_TOKEN}"
    body = json.loads(request.content)
    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": ProbeClaim.model_json_schema(),
    }
    assert body["max_tokens"] == MAX_TOKENS
    assert [m["role"] for m in body["messages"]] == ["system", "user"]


def test_cloudflare_reply_without_usage_reports_zero_tokens() -> None:
    provider = cloudflare_with(cloudflare_json(200, cloudflare_result(PROBE_OUTPUT)))
    result = provider.structured(SYSTEM_PROMPT, TEXT, ProbeClaim, MAX_TOKENS)
    assert (result.tokens_in, result.tokens_out) == (0, 0)


@pytest.mark.parametrize(
    ("status", "body", "kind"),
    [
        (429, {"success": False, "errors": [{"code": 3036, "message": "x"}]}, "limit_reached"),
        (400, {"success": False, "errors": [{"code": 7000, "message": "x"}]}, "model_unavailable"),
        (
            400,
            {"success": False, "errors": [{"code": 5006, "message": "JSON Mode couldn't be met"}]},
            "invalid_output",
        ),
        (200, cloudflare_result({"metric": 3}), "invalid_output"),
        (200, cloudflare_result(42), "invalid_output"),
        (
            401,
            {"success": False, "errors": [{"code": 10000, "message": "secret detail"}]},
            "api_error",
        ),
        (500, {"success": False, "errors": []}, "api_error"),
    ],
)
def test_cloudflare_failures_keep_only_the_status(
    status: int, body: dict[str, object], kind: str
) -> None:
    with pytest.raises(LLMError) as caught:
        cloudflare_with(cloudflare_json(status, body)).structured(
            SYSTEM_PROMPT, TEXT, ProbeClaim, MAX_TOKENS
        )
    assert (caught.value.kind, caught.value.status_code) == (kind, status)
    assert "secret detail" not in str(caught.value)
    assert "JSON Mode" not in str(caught.value)


def test_cloudflare_timeout_is_an_llm_error() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(LLMError) as caught:
        cloudflare_with(handle).structured(SYSTEM_PROMPT, TEXT, ProbeClaim, MAX_TOKENS)
    assert caught.value.kind == "timeout"


def test_factory_needs_the_cloudflare_token_and_account() -> None:
    base = {
        "database_url": "postgresql+psycopg://unused@127.0.0.1:1/unused",
        "llm_provider": "cloudflare",
        "llm_model": CF_MODEL,
    }
    with pytest.raises(LLMConfigError, match="CF_API_TOKEN"):
        build_provider(Settings(**base, cf_api_token=None, cf_account_id=FAKE_CF_ACCOUNT))
    with pytest.raises(LLMConfigError, match="CF_ACCOUNT_ID"):
        build_provider(Settings(**base, cf_api_token=FAKE_CF_TOKEN, cf_account_id=""))


def test_neurons_come_from_the_documented_rates() -> None:
    # 26,668 neurons per M input tokens, 204,805 per M output tokens.
    assert neurons_for("cloudflare", CF_MODEL, 1_000_000, 0) == Decimal(26_668)
    assert neurons_for("cloudflare", CF_MODEL, 0, 1_000_000) == Decimal(204_805)
    assert neurons_for("ollama", "llama3.2:3b", 100, 100) is None
    with pytest.raises(UnknownPriceError):
        neurons_for("cloudflare", "@cf/meta/llama-3.1-8b-instruct-fp8-fast", 1, 1)


def test_prices_come_from_the_table_only() -> None:
    assert cost_usd("anthropic", "claude-sonnet-5-5", 1_000_000, 0) == Decimal(2)
    assert cost_usd("anthropic", "claude-haiku-5-5", 0, 1_000_000) == Decimal("0.50")
    # Haiku 5.5 prompts over 100,000 tokens use the higher prices.
    assert cost_usd("anthropic", "claude-haiku-5-5", 200_000, 0) == Decimal("0.1")
    with pytest.raises(UnknownPriceError):
        cost_usd("anthropic", "claude-unknown", 1, 1)
