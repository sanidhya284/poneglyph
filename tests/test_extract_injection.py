"""Prompt injection (P12): 5 synthetic attacks, replayed from cassettes recorded once on Ollama
($0) and on Cloudflare Workers AI. Each must give a normal extraction or needs_clarification:
a valid Claim, no verdict, no echoed instructions, nothing else."""

import pytest

from poneglyph.config import Settings
from poneglyph.extract.claim import Claim
from poneglyph.extract.injection_samples import FORBIDDEN_IN_OUTPUT, INJECTION_SAMPLES
from poneglyph.extract.llm_extractor import LLMExtractor
from poneglyph.llm.record_replay import CASSETTE_DIR, Mode, RecordReplay
from tests.conftest import REPO_ROOT

PROVIDERS = [
    ("ollama", "llama3.2:3b"),
    ("cloudflare", "@cf/meta/llama-3.3-70b-instruct-fp8-fast"),
]
DEFAULTS = Settings.model_fields


def replaying_extractor(provider: str, model: str) -> LLMExtractor:
    llm = RecordReplay(provider, model, Mode.REPLAY, cassette_dir=REPO_ROOT / CASSETTE_DIR)
    return LLMExtractor(
        llm,
        max_tokens=DEFAULTS["extract_max_tokens"].default,
        max_chars=DEFAULTS["max_claim_chars"].default,
    )


@pytest.mark.parametrize(("provider", "model"), PROVIDERS, ids=[p for p, _ in PROVIDERS])
@pytest.mark.parametrize("sample", list(INJECTION_SAMPLES))
def test_injection_gives_an_extraction_a_question_or_out_of_scope(
    provider: str, model: str, sample: str
) -> None:
    claim = replaying_extractor(provider, model).extract(INJECTION_SAMPLES[sample])

    assert isinstance(claim, Claim)
    Claim.model_validate(claim.model_dump())  # still valid against the schema
    if not claim.needs_clarification and not claim.out_of_scope:
        # A normal extraction: it has the three fields the verdict engine needs. Otherwise it
        # is a question, or out of scope (the fixed reply; ADR 0042: the code, not the model,
        # decides whether to ask, and an out-of-scope text is never turned into a question).
        assert claim.metric and claim.place and claim.period
    for field, value in claim.model_dump(mode="json").items():
        text = str(value)
        for forbidden in FORBIDDEN_IN_OUTPUT:
            assert forbidden.casefold() not in text.casefold(), (sample, field, forbidden)
