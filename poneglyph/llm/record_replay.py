"""Record/replay wrapper around a provider (ADR 0022).

Modes:
- replay (default): answer from a cassette file. A missing cassette is an error; replay
  NEVER falls through to a live call, and needs no provider object, key or network.
- record: call the provider (through the budget guard), save the result as a cassette.
  A live call that fails after the model may have run is written to the ledger at its
  worst-case cost and neurons (ADR 0024), so a failure never hides spend from the caps.
- live: call the provider (through the budget guard), save nothing.

A cassette is keyed by a SHA-256 of everything that determines the request: provider, model,
prompt version, system prompt, output schema, max_tokens and the SHA-256 of the user text.
It stores the validated output, token counts, cost and latency, or, for a reply that failed
validation, only `error_kind: invalid_output`, which replay re-raises (ADR 0026). It never
stores the user text itself, request headers, or anything from the client, so it can't hold
the API key or a pasted claim. Cassettes live in eval/cassettes/<provider>/<model>/<key>.json.
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from poneglyph.llm.budget import BudgetGuard, estimate_max_cost, estimate_max_neurons
from poneglyph.llm.pricing import neurons_for
from poneglyph.llm.provider import LLMError, LLMProvider, StructuredResult

CASSETTE_DIR = Path("eval/cassettes")


# LLMError kinds a cassette may record instead of an output (ADR 0026): the reply was unusable
# for this input, so replay must raise the same error. Transient errors are never recorded.
RECORDED_FAILURE_KINDS = frozenset({"invalid_output"})

# LLMError kinds where the model never ran, so nothing was used and nothing is recorded.
NO_INFERENCE_KINDS = frozenset({"connection_error", "model_unavailable", "limit_reached"})


class Mode(StrEnum):
    REPLAY = "replay"
    RECORD = "record"
    LIVE = "live"


class CassetteMissingError(Exception):
    """Replay mode found no cassette for this request."""


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class RequestKey:
    provider: str
    model: str
    prompt_version: str
    system_sha256: str
    schema_sha256: str
    max_tokens: int
    user_text_sha256: str

    def digest(self) -> str:
        canonical = json.dumps(self.__dict__, sort_keys=True, separators=(",", ":"))
        return sha256_text(canonical)


def request_key(
    provider: str,
    model: str,
    prompt_version: str,
    system: str,
    output: type[BaseModel],
    max_tokens: int,
    user_text: str,
) -> RequestKey:
    schema = json.dumps(output.model_json_schema(), sort_keys=True, separators=(",", ":"))
    return RequestKey(
        provider=provider,
        model=model,
        prompt_version=prompt_version,
        system_sha256=sha256_text(system),
        schema_sha256=sha256_text(schema),
        max_tokens=max_tokens,
        user_text_sha256=sha256_text(user_text),
    )


class RecordReplay:
    """Same interface as a provider, plus a prompt version and a purpose for the ledger."""

    def __init__(
        self,
        provider_name: str,
        model: str,
        mode: Mode,
        provider: LLMProvider | None = None,
        budget: BudgetGuard | None = None,
        cassette_dir: Path = CASSETTE_DIR,
        purpose: str = "unspecified",
    ) -> None:
        if mode is not Mode.REPLAY and (provider is None or budget is None):
            raise ValueError(f"{mode} mode needs a provider and a budget guard")
        if provider is not None and (provider.name, provider.model) != (provider_name, model):
            raise ValueError("provider does not match provider_name/model")
        self._provider_name = provider_name
        self._model = model
        self._mode = mode
        self._provider = provider
        self._budget = budget
        self._cassette_dir = cassette_dir
        self._purpose = purpose

    @property
    def name(self) -> str:
        return self._provider_name

    @property
    def model(self) -> str:
        return self._model

    @property
    def mode(self) -> Mode:
        return self._mode

    @property
    def budget(self) -> BudgetGuard | None:
        return self._budget

    def cassette_path(self, key: str) -> Path:
        # The model id is a fixed setting, not user input; ":" (Ollama tags) is made path-safe.
        model_dir = self._model.replace(":", "_").replace("/", "_")
        return self._cassette_dir / self._provider_name / model_dir / f"{key}.json"

    def structured[T: BaseModel](
        self,
        system: str,
        user_text: str,
        output: type[T],
        max_tokens: int,
        prompt_version: str,
    ) -> StructuredResult[T]:
        key_fields = request_key(
            self._provider_name, self._model, prompt_version, system, output, max_tokens, user_text
        )
        key = key_fields.digest()
        path = self.cassette_path(key)

        if self._mode is Mode.REPLAY:
            return self._replay(path, output)

        assert self._provider is not None and self._budget is not None  # checked in __init__
        self._budget.check(
            self._provider_name, self._model, len(system) + len(user_text), max_tokens
        )
        prompt_chars = len(system) + len(user_text)
        try:
            result = self._provider.structured(system, user_text, output, max_tokens)
        except LLMError as exc:
            if exc.kind not in NO_INFERENCE_KINDS:
                # The model may have run (and used neurons or been billed) even though the
                # reply was unusable: record the worst case so the daily caps stay conservative.
                self._budget.record(
                    provider=self._provider_name,
                    model=self._model,
                    purpose=self._purpose,
                    cassette_key=None,
                    tokens_in=0,
                    tokens_out=0,
                    cost_usd=estimate_max_cost(
                        self._provider_name, self._model, prompt_chars, max_tokens
                    ),
                    latency_ms=0,
                    neurons=estimate_max_neurons(
                        self._provider_name, self._model, prompt_chars, max_tokens
                    ),
                )
            if self._mode is Mode.RECORD and exc.kind in RECORDED_FAILURE_KINDS:
                # A property of this input and model, so replay must reproduce it (ADR 0026).
                write_failure_cassette(path, key, key_fields, exc.kind)
            raise
        neurons = neurons_for(self._provider_name, self._model, result.tokens_in, result.tokens_out)
        if neurons is not None and result.tokens_in == 0 and result.tokens_out == 0:
            # No usage in the reply: record the worst case so the daily cap stays conservative.
            neurons = estimate_max_neurons(
                self._provider_name, self._model, prompt_chars, max_tokens
            )
        self._budget.record(
            provider=self._provider_name,
            model=self._model,
            purpose=self._purpose,
            cassette_key=key if self._mode is Mode.RECORD else None,
            tokens_in=result.tokens_in,
            tokens_out=result.tokens_out,
            cost_usd=result.cost_usd,
            latency_ms=result.latency_ms,
            neurons=neurons,
        )
        if self._mode is Mode.RECORD:
            write_cassette(path, key, key_fields, result)
        return result

    def _replay[T: BaseModel](self, path: Path, output: type[T]) -> StructuredResult[T]:
        if not path.is_file():
            raise CassetteMissingError(
                f"no cassette at {path}; record it with `poneglyph llm check --record` "
                "(a live call, billed on hosted providers)"
            )
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        error_kind = data.get("error_kind")
        if error_kind is not None:
            raise LLMError(self._provider_name, str(error_kind))
        return StructuredResult(
            output=output.model_validate(data["output"]),
            model=data["model"],
            tokens_in=data["tokens_in"],
            tokens_out=data["tokens_out"],
            cost_usd=Decimal(data["cost_usd"]),
            latency_ms=data["latency_ms"],
        )


def write_cassette(
    path: Path, key: str, key_fields: RequestKey, result: StructuredResult[Any]
) -> None:
    """Whitelist of fields only: nothing from the client or request headers is written."""
    document = {
        "key": key,
        "request": key_fields.__dict__,
        "output": result.output.model_dump(mode="json"),
        "model": result.model,
        "tokens_in": result.tokens_in,
        "tokens_out": result.tokens_out,
        "cost_usd": str(result.cost_usd),
        "latency_ms": result.latency_ms,
        "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_failure_cassette(path: Path, key: str, key_fields: RequestKey, error_kind: str) -> None:
    """A cassette for a call whose reply was unusable: replay re-raises LLMError(error_kind)."""
    document = {
        "key": key,
        "request": key_fields.__dict__,
        "error_kind": error_kind,
        "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
