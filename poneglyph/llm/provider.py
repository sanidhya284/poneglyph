"""The provider interface every LLM backend implements, and its result and error types.

A provider does one thing: send a fixed system prompt plus one piece of user text, and return
a Pydantic object validated against a schema (rule 8: pasted text only ever goes into fixed,
schema-validated calls). Verdicts are never asked of it (rule 1).
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from pydantic import BaseModel


@dataclass(frozen=True)
class StructuredResult[T: BaseModel]:
    """A validated model output plus what it cost."""

    output: T
    model: str
    tokens_in: int
    tokens_out: int
    cost_usd: Decimal
    latency_ms: int


@dataclass
class Usage:
    """Tokens and cost summed over one request's calls (for query_log)."""

    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: Decimal = Decimal(0)
    # Model latency as returned by the call (recorded latency when replayed), for the eval.
    latency_ms: int = 0

    def add(self, result: "StructuredResult[BaseModel]") -> None:
        self.tokens_in += result.tokens_in
        self.tokens_out += result.tokens_out
        self.cost_usd += result.cost_usd
        self.latency_ms += result.latency_ms


class LLMError(Exception):
    """A provider call failed.

    Built only from fixed fields (provider, kind, status code, request id), never from the
    SDK's exception text, so nothing from the request (headers, key) can leak into an error
    message or a log line.
    """

    def __init__(
        self,
        provider: str,
        kind: str,
        status_code: int | None = None,
        request_id: str | None = None,
    ) -> None:
        self.provider = provider
        self.kind = kind
        self.status_code = status_code
        self.request_id = request_id
        parts = [f"{provider}: {kind}"]
        if status_code is not None:
            parts.append(f"status {status_code}")
        if request_id:
            parts.append(f"request id {request_id}")
        super().__init__(", ".join(parts))


class LLMProvider(Protocol):
    """What the extractor and explainer depend on. Implementations: Ollama, Cloudflare,
    Anthropic."""

    @property
    def name(self) -> str: ...

    @property
    def model(self) -> str: ...

    def structured[T: BaseModel](
        self, system: str, user_text: str, output: type[T], max_tokens: int
    ) -> StructuredResult[T]: ...
