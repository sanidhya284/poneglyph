"""`poneglyph warm-examples` (ADR 0040), on replayed cassettes: the cost comes first, each
example gets PASS/FAIL against its expected verdict, and a second run is all cached."""

from sqlalchemy import Engine
from sqlalchemy.orm import sessionmaker

from poneglyph.config import Settings
from poneglyph.explain.writer import ExplanationWriter
from poneglyph.extract.llm_extractor import build_llm_extractor
from poneglyph.llm.factory import build_llm
from poneglyph.llm.record_replay import Mode
from poneglyph.pipeline import Pipeline
from poneglyph.web.examples import Example
from poneglyph.web.warm import warm_examples
from tests.test_api_check import BIHAR, CLOUDFLARE, MIZORAM, engine  # noqa: F401 (fixture)

EXAMPLES = (
    Example(BIHAR, "SUPPORTED", "syn-0001"),
    Example(MIZORAM, "CONTRADICTED", "syn-0002"),
)


def replay_pipeline(url: str) -> Pipeline:
    settings = Settings(
        database_url=url, llm_provider=CLOUDFLARE[0], llm_model=CLOUDFLARE[1], llm_mode="replay"
    )
    return Pipeline(
        extractor=build_llm_extractor(settings, purpose="check", mode=Mode.REPLAY),
        writer=ExplanationWriter(
            build_llm(settings, purpose="check_explain", mode=Mode.REPLAY),
            settings.explain_max_tokens,
        ),
        settings=settings,
        provider=settings.llm_provider,
        model=settings.llm_model,
    )


def test_cost_first_then_pass_and_then_all_cached(
    engine: Engine,  # noqa: F811
    migrated_db_url: str,
) -> None:
    lines: list[str] = []
    sessions = sessionmaker(engine)
    first = warm_examples(sessions, replay_pipeline(migrated_db_url), EXAMPLES, lines.append)
    assert lines[0].startswith("about to make 2 live extraction call(s)")
    assert lines[1].startswith("plus at most 2 explanation call(s)")
    assert [r.passed for r in first] == [True, True]
    assert [r.cached for r in first] == [False, False]
    assert lines[2].startswith("PASS  syn-0001") and lines[3].startswith("PASS  syn-0002")

    lines.clear()
    second = warm_examples(sessions, replay_pipeline(migrated_db_url), EXAMPLES, lines.append)
    assert all(r.cached and r.passed for r in second)
    assert lines[-1] == "2/2 PASS, 2 cached"


def test_a_wrong_expectation_is_a_fail(engine: Engine, migrated_db_url: str) -> None:  # noqa: F811
    lines: list[str] = []
    wrong = (Example(MIZORAM, "SUPPORTED", "made-up"),)
    [result] = warm_examples(
        sessionmaker(engine), replay_pipeline(migrated_db_url), wrong, lines.append
    )
    assert not result.passed
    assert lines[2].startswith("FAIL  made-up  expected SUPPORTED, got CONTRADICTED")
