"""The CI eval gate (P20, ADR 0033).

Replays the synthetic eval set, and the smoke set once eval/claims/smoke.txt lists ids,
through the full /check pipeline on the committed fixture data, and fails on any flip
against eval/baselines/<set>.json. It runs under the autouse socket block in conftest.py,
so a live model call (or any off-machine connection) fails it: that is the proof CI makes
no network calls.

To accept a deliberate change: `make eval-baseline`, then commit the baseline with a reason.
"""

import os

import pytest
from sqlalchemy import Engine

from poneglyph.config import Settings
from poneglyph.evaluation.baseline import (
    baseline_flips,
    baseline_from_report,
    read_baseline,
    write_baseline,
)
from poneglyph.evaluation.harness import ClaimSet, choose_claims, run
from poneglyph.evaluation.validate import read_smoke_list
from tests.conftest import REPO_ROOT

CLAIMS_ROOT = REPO_ROOT / "eval/claims"
MANIFEST = REPO_ROOT / "data/raw/manifest.json"
BASELINES = REPO_ROOT / "eval/baselines"
UPDATE = os.environ.get("UPDATE_EVAL_BASELINE") == "1"

pytestmark = pytest.mark.evalgate


def gate_settings(url: str) -> Settings:
    settings = Settings(
        database_url=url,
        llm_provider="cloudflare",
        llm_model="@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        llm_mode="replay",
        poneglyph_env="dev",
    )
    assert settings.llm_mode == "replay"
    return settings


def check_against_baseline(claim_set: ClaimSet, name: str, url: str) -> None:
    output = run(claim_set, gate_settings(url), reports_root=REPO_ROOT / "eval/reports", echo=print)
    current = baseline_from_report(output.report)
    path = BASELINES / f"{name}.json"
    if UPDATE:
        write_baseline(path, current)
        print(f"wrote {path.relative_to(REPO_ROOT)} ({len(current['claims'])} claims)")
        return
    if not path.is_file():
        pytest.fail(f"no baseline at {path.relative_to(REPO_ROOT)}: run `make eval-baseline`")
    flips = baseline_flips(read_baseline(path), current)
    if flips:
        pytest.fail(
            f"{len(flips)} change(s) against {path.relative_to(REPO_ROOT)}:\n  "
            + "\n  ".join(flips)
            + "\nIf intended, run `make eval-baseline` and commit the baseline with a reason.",
            pytrace=False,
        )


def test_synthetic_eval_matches_baseline(eval_engine: Engine, migrated_db_url: str) -> None:
    claim_set = choose_claims(
        None, CLAIMS_ROOT / "synthetic-eval", False, False, None, manifest=MANIFEST
    )
    check_against_baseline(claim_set, "synthetic-eval", migrated_db_url)


def test_smoke_matches_baseline(eval_engine: Engine, migrated_db_url: str) -> None:
    if not read_smoke_list(CLAIMS_ROOT):
        pytest.skip("eval/claims/smoke.txt has no ids yet; the smoke set joins the gate then")
    claim_set = choose_claims(None, None, True, False, None, root=CLAIMS_ROOT, manifest=MANIFEST)
    check_against_baseline(claim_set, "smoke", migrated_db_url)
