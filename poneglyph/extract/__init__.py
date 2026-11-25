"""Claim extraction: the Claim schema, the LLM extractor and a rules baseline.

Every extractor has the same interface (`Extractor`), so the eval can swap them.
"""

from typing import Protocol

from poneglyph.extract.claim import Claim
from poneglyph.llm.provider import Usage


class Extractor(Protocol):
    @property
    def name(self) -> str: ...

    def extract(self, text: str) -> Claim: ...


class TrackedExtractor(Extractor, Protocol):
    """An extractor that also reports the tokens, cost and latency of its last call."""

    last_usage: Usage
