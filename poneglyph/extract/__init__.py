"""Claim extraction: the Claim schema, the LLM extractor and a rules baseline.

Every extractor has the same interface (`Extractor`), so the eval can swap them.
"""

from typing import Protocol

from poneglyph.extract.claim import Claim


class Extractor(Protocol):
    @property
    def name(self) -> str: ...

    def extract(self, text: str) -> Claim: ...
