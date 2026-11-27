"""GET /api/eval-summary (ADR 0040): only real (non-synthetic) reports, newest first, values as
written; "pending" otherwise, so the page never shows a placeholder number."""

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from poneglyph.config import Settings
from poneglyph.web.eval_summary import DEFAULT_REPORTS_DIR, latest_summary, split_summaries
from poneglyph.web.routes import add_web


def report(
    synthetic: bool, accuracy: str = "0.8000", n: int = 5, claims: str = "dev"
) -> dict[str, Any]:
    correct = round(float(accuracy) * n)
    overall = {
        "n": n,
        "verdict_accuracy": {"accuracy": accuracy, "correct": correct, "n": n},
        "citations": {"accuracy": "1.0000", "correct": 3, "n": 3},
        "not_verifiable_recall": "0.5000",
        "per_class": {"SUPPORTED": {"tp": 1, "fp": 0, "fn": 0}},
    }
    return {
        "synthetic": synthetic,
        "metrics": {"overall": overall},
        "run": {"claims": claims, "git_sha": "abc123"},
        "claims": [],
    }


def write(folder: Path, name: str, body: dict[str, Any]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(json.dumps(body), encoding="utf-8")


def test_pending_when_there_is_no_report(tmp_path: Path) -> None:
    assert latest_summary(tmp_path).status == "pending"
    assert latest_summary(tmp_path / "missing").status == "pending"


def test_synthetic_reports_are_never_shown(tmp_path: Path) -> None:
    write(
        tmp_path / "synthetic", "2026-12-01-eval-synthetic-eval-llm-cloudflare.json", report(False)
    )
    write(tmp_path, "2026-12-02-eval-synthetic-eval-llm-cloudflare.json", report(True))
    assert latest_summary(tmp_path).status == "pending"


def test_a_report_without_the_synthetic_flag_is_treated_as_synthetic(tmp_path: Path) -> None:
    body = report(False)
    del body["synthetic"]
    write(tmp_path, "2026-12-02-eval-dev-llm-cloudflare.json", body)
    assert latest_summary(tmp_path).status == "pending"


def test_the_newest_real_report_wins_with_its_own_values(tmp_path: Path) -> None:
    write(tmp_path, "2026-12-01-eval-dev-llm-cloudflare.json", report(False, "0.6000"))
    write(tmp_path, "2026-12-03-eval-dev-llm-cloudflare.json", report(False, "0.8000"))
    write(tmp_path, "2026-12-04-eval-synthetic-eval-llm-cloudflare.json", report(True, "1.0000"))
    write(tmp_path, "notes.json", report(False, "0.1000"))  # not a report name
    summary = latest_summary(tmp_path)
    assert summary.status == "ready"
    assert summary.date == "2026-12-03"
    assert summary.report_file == "eval/reports/2026-12-03-eval-dev-llm-cloudflare.json"
    assert summary.verdict_accuracy is not None
    assert summary.verdict_accuracy.accuracy == "0.8000"
    assert summary.not_verifiable_recall == "0.5000"
    assert summary.claims == "dev" and summary.git_sha == "abc123"


def test_an_unreadable_newest_report_falls_back_to_the_previous_one(tmp_path: Path) -> None:
    write(tmp_path, "2026-12-01-eval-dev-llm-cloudflare.json", report(False, "0.6000"))
    (tmp_path / "2026-12-02-eval-dev-llm-cloudflare.json").write_text("{not json")
    assert latest_summary(tmp_path).date == "2026-12-01"


def test_endpoint_reads_the_given_folder(tmp_path: Path) -> None:
    app = FastAPI()
    add_web(app, Settings(database_url="postgresql+psycopg://x:y@localhost:1/z"), tmp_path)
    c = TestClient(app)
    body = c.get("/api/eval-summary").json()
    assert body["test"]["status"] == "pending" and body["dev"]["status"] == "pending"
    write(tmp_path, "2026-12-03-eval-dev-llm-cloudflare.json", report(False))
    body = c.get("/api/eval-summary").json()
    assert body["dev"]["status"] == "ready" and body["test"]["status"] == "pending"


def test_the_repos_own_summary_is_its_newest_real_report() -> None:
    # The page shows exactly what the newest committed non-synthetic report says, or "pending".
    real = sorted(
        path
        for path in DEFAULT_REPORTS_DIR.glob("*-eval-*.json")
        if json.loads(path.read_text(encoding="utf-8")).get("synthetic") is False
    )
    summary = latest_summary(DEFAULT_REPORTS_DIR)
    if not real:
        assert summary.status == "pending"
        return
    newest = json.loads(real[-1].read_text(encoding="utf-8"))
    overall = newest["metrics"]["overall"]
    assert summary.status == "ready"
    assert summary.report_file == f"eval/reports/{real[-1].name}"
    assert summary.verdict_accuracy is not None
    assert summary.verdict_accuracy.accuracy == overall["verdict_accuracy"]["accuracy"]
    assert summary.n == overall["n"]


def test_test_and_dev_are_kept_apart(tmp_path: Path) -> None:
    write(tmp_path, "2026-12-03-eval-dev-llm-cloudflare.json", report(False, "1.0000"))
    write(
        tmp_path, "2026-12-02-eval-test-llm-cloudflare.json", report(False, "0.7000", claims="test")
    )
    write(
        tmp_path,
        "2026-12-04-eval-smoke-llm-cloudflare.json",
        report(False, "0.1000", claims="smoke"),
    )
    splits = split_summaries(tmp_path)
    assert splits.test.verdict_accuracy is not None and splits.dev.verdict_accuracy is not None
    assert splits.test.verdict_accuracy.accuracy == "0.7000"  # never the newer dev or smoke run
    assert splits.dev.verdict_accuracy.accuracy == "1.0000"


def test_page_labels_the_dev_set_as_used_for_tuning_and_puts_test_first() -> None:
    js = (Path(__file__).resolve().parents[1] / "poneglyph/web/static/app.js").read_text()
    assert "used for tuning (failures found here were fixed), " in js
    assert '"not an independent result"' in js
    assert js.index('"Held-out test set"') < js.index("Development set, ")
