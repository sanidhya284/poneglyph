"""Eval harness (P18, ADR 0031): choosing claims, the record pre-flight, synthetic report
placement, eval_runs, and byte-identical replay runs on eval/claims/synthetic-eval."""

import json
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, create_engine, select
from sqlalchemy.orm import Session

from poneglyph.config import Settings
from poneglyph.db.models import EvalRun
from poneglyph.dimensions import Indicator
from poneglyph.evaluation import harness
from poneglyph.evaluation.harness import (
    SYNTHETIC_BANNER,
    HarnessError,
    choose_claims,
    preflight,
    report_dir,
    run,
)
from poneglyph.ingest.approved_synonyms import load_approved_synonyms
from poneglyph.ingest.geographies import load_geographies
from poneglyph.ingest.indicator_aliases import load_indicator_aliases
from poneglyph.ingest.plfs import ingest_plfs
from poneglyph.ingest.plfs_files import PlfsApiFiles
from tests.conftest import REPO_ROOT
from tests.test_plfs_ingest import add_sources

SYNTHETIC = REPO_ROOT / "eval/claims/synthetic-eval"
MANIFEST = REPO_ROOT / "data/raw/manifest.json"


@pytest.fixture
def engine(migrated_db_url: str, plfs_fixture_files: PlfsApiFiles) -> Iterator[Engine]:
    engine = create_engine(migrated_db_url)
    with Session(engine) as session, session.begin():
        load_geographies(session, plfs_fixture_files)
        load_indicator_aliases(session)
        sources = add_sources(session)
        # The fixture sources stand in for the real files; citations compare source paths.
        sources[Indicator.UR].raw_path = "data/raw/plfs/plfs_2025_annual_ur.json"
        ingest_plfs(session, plfs_fixture_files, sources)
        load_approved_synonyms(session)
    yield engine
    engine.dispose()


def settings(url: str, **changes: Any) -> Settings:
    base: dict[str, Any] = {
        "database_url": url,
        "llm_provider": "cloudflare",
        "llm_model": "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        "llm_mode": "replay",
        "poneglyph_env": "dev",
    }
    base.update(changes)
    return Settings(**base)


def synthetic_set() -> harness.ClaimSet:
    return choose_claims(None, SYNTHETIC, False, False, None, manifest=MANIFEST)


# --- choosing claims -------------------------------------------------------------------


def test_test_split_needs_i_know(tmp_path: Path) -> None:
    with pytest.raises(HarnessError, match="--i-know"):
        choose_claims("test", None, False, False, None, root=tmp_path, manifest=MANIFEST)
    (tmp_path / "test").mkdir()
    with pytest.raises(HarnessError, match="no claims"):
        choose_claims("test", None, False, True, None, root=tmp_path, manifest=MANIFEST)


def test_exactly_one_source_of_claims(tmp_path: Path) -> None:
    with pytest.raises(HarnessError, match="exactly one"):
        choose_claims("dev", SYNTHETIC, False, False, None, root=tmp_path, manifest=MANIFEST)
    with pytest.raises(HarnessError, match="exactly one"):
        choose_claims(None, None, False, False, None, root=tmp_path, manifest=MANIFEST)


def test_empty_smoke_list_says_so(tmp_path: Path) -> None:
    (tmp_path / "smoke.txt").write_text("# nothing yet\n", encoding="utf-8")
    with pytest.raises(HarnessError, match="smoke.txt\\) is empty"):
        choose_claims(None, None, True, False, None, root=tmp_path, manifest=MANIFEST)


def test_synthetic_set_is_marked_and_limited() -> None:
    claim_set = choose_claims(None, SYNTHETIC, False, False, 2, manifest=MANIFEST)
    assert claim_set.synthetic and claim_set.label == "synthetic-eval"
    assert [c.id for c in claim_set.claims] == ["syn-0001", "syn-0002"]


# --- report placement ------------------------------------------------------------------


def test_synthetic_reports_go_only_under_synthetic(tmp_path: Path) -> None:
    assert report_dir(tmp_path, synthetic=True) == tmp_path / "synthetic"
    assert report_dir(tmp_path, synthetic=False) == tmp_path
    assert "synthetic" not in report_dir(tmp_path, synthetic=False).parts[-1:]


# --- the record pre-flight -------------------------------------------------------------


def test_preflight_refuses_over_the_remaining_cap() -> None:
    s = settings("postgresql+psycopg://x@127.0.0.1:1/x")
    with pytest.raises(HarnessError, match="refused before any call.*2,820 neurons.*left 1,652.9"):
        preflight(s, Decimal(2820), None, Decimal("347.1"))
    line = preflight(s, Decimal(2820), 4000, Decimal("347.1"))
    assert "left 3,652.9 (--cap-override)" in line


def test_refusal_makes_no_call(
    engine: Engine, migrated_db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_pipeline(*_: object) -> None:
        raise AssertionError("no pipeline (and no call) may be built after a refusal")

    monkeypatch.setattr(harness, "build_pipeline", no_pipeline)
    with pytest.raises(HarnessError, match="refused before any call"):
        run(
            synthetic_set(),
            settings(migrated_db_url, cf_daily_neuron_cap_dev=100),
            record=True,
            reports_root=tmp_path,
            echo=lambda _: None,
        )
    with Session(engine) as session:
        assert session.scalars(select(EvalRun)).all() == []


def test_cap_override_only_for_record(engine: Engine, migrated_db_url: str, tmp_path: Path) -> None:
    with pytest.raises(HarnessError, match="--cap-override only applies"):
        run(synthetic_set(), settings(migrated_db_url), cap_override=4000, reports_root=tmp_path)


# --- replay runs -----------------------------------------------------------------------


def test_two_replay_runs_give_identical_reports(
    engine: Engine, migrated_db_url: str, tmp_path: Path
) -> None:
    s = settings(migrated_db_url)
    first = run(synthetic_set(), s, write_report=True, reports_root=tmp_path / "a")
    second = run(synthetic_set(), s, write_report=True, reports_root=tmp_path / "b")
    assert first.report_path is not None and second.report_path is not None
    # Synthetic runs write only under synthetic/.
    assert first.report_path.parent == tmp_path / "a" / "synthetic"
    assert first.report_path.read_bytes() == second.report_path.read_bytes()
    md_a = first.report_path.with_suffix(".md").read_text(encoding="utf-8")
    md_b = second.report_path.with_suffix(".md").read_text(encoding="utf-8")
    assert md_a == md_b and md_a.splitlines()[0] == SYNTHETIC_BANNER


def test_report_has_every_section_split_three_ways(
    engine: Engine, migrated_db_url: str, tmp_path: Path
) -> None:
    output = run(synthetic_set(), settings(migrated_db_url), reports_root=tmp_path)
    report = output.report
    assert report["synthetic"] is True and report["run"]["n_claims"] == 6
    for group in ("overall", "human", "llm_assisted"):
        metrics = report["metrics"][group]
        for key in (
            "verdict_accuracy",
            "confusion",
            "per_class",
            "not_verifiable_recall",
            "fields",
            "citations",
            "misleading_rule",
            "explanation_template_fallback",
            "latency_ms",
            "neurons",
            "cost_usd",
        ):
            assert key in metrics, (group, key)
    overall = report["metrics"]["overall"]
    assert overall["verdict_accuracy"]["n"] == 6
    assert overall["citations"]["n"] == 3  # SUPPORTED, CONTRADICTED and MISLEADING claims
    json.dumps(report)  # serialisable


def test_each_run_is_recorded_in_eval_runs(
    engine: Engine, migrated_db_url: str, tmp_path: Path
) -> None:
    run(synthetic_set(), settings(migrated_db_url), reports_root=tmp_path)
    with Session(engine) as session:
        [row] = session.scalars(select(EvalRun)).all()
        assert len(row.git_sha) == 40 and row.synthetic is True and row.mode == "replay"
        assert len(row.claims_hash) == 64 and row.n_claims == 6
        assert row.prompt_versions == {"extract": "extract-v2", "explain": "explain-v1"}
        assert "data/raw/plfs/plfs_2025_annual_ur.json" in row.dataset_hashes
        assert row.cap_override is None and row.report_path is None


# --- the pre-flight estimate (ADR 0032) ------------------------------------------------


def add_calls(engine: Engine, purpose: str, values: list[int]) -> None:
    from datetime import UTC, datetime

    from poneglyph.db.models import LlmCall

    with Session(engine) as session, session.begin():
        for value in values:
            session.add(
                LlmCall(
                    created_at=datetime(2026, 1, 1, tzinfo=UTC),  # not today: no effect on the cap
                    provider="cloudflare",
                    model="@cf/meta/llama-3.3-70b-instruct-fp8-fast",
                    purpose=purpose,
                    cassette_key=None,
                    tokens_in=1,
                    tokens_out=1,
                    cost_usd=Decimal(0),
                    latency_ms=1,
                    neurons=Decimal(value),
                )
            )


def estimate(engine: Engine, url: str) -> tuple[Decimal, list[str]]:
    from sqlalchemy.orm import sessionmaker

    return harness.estimate_run_neurons(
        settings(url), synthetic_set().claims, "llm", sessionmaker(bind=engine)
    )


def test_estimate_is_worst_case_with_too_few_recorded_calls(
    engine: Engine, migrated_db_url: str
) -> None:
    add_calls(engine, "eval", list(range(9)))  # 9 < 10
    total, lines = estimate(engine, migrated_db_url)
    assert total == harness.worst_case_neurons(
        settings(migrated_db_url), synthetic_set().claims, "llm"
    )
    assert all("worst case" in line for line in lines) and len(lines) == 2


def test_estimate_uses_recorded_p95_times_1_5(engine: Engine, migrated_db_url: str) -> None:
    add_calls(engine, "eval", list(range(10, 30)))  # 20 calls: p95 (nearest rank) = 28
    total, lines = estimate(engine, migrated_db_url)
    extraction, explanation = lines
    assert (
        "recorded p95 28.0 x 1.5 x 6 claims = 252 neurons (from 20 recorded 'eval' calls)"
        in extraction
    )
    assert "worst case" in explanation  # no explanation calls recorded
    worst_explain = 6 * harness.worst_explanation(settings(migrated_db_url))
    assert total == Decimal(252) + worst_explain
