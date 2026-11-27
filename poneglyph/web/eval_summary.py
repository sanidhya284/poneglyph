"""GET /api/eval-summary: headline numbers from the newest NON-synthetic eval report (ADR 0040).

Only `<reports>/*.json` at the top level is read (synthetic runs live in `synthetic/` and are
never shown), and a file whose own "synthetic" flag is true is skipped too. With no such report
the answer is {"status": "pending"} and the page says "Evaluation in progress": never a
placeholder number. Values are passed through as the report wrote them.
"""

import json
import logging
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

logger = logging.getLogger(__name__)

# The harness names reports "<YYYY-MM-DD>-eval-<claims>-<extractor>-<provider>.json".
REPORT_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})-eval-.+\.json$")
# Where reports are: eval/reports in a checkout, /app/eval/reports in the prod image.
DEFAULT_REPORTS_DIR = Path(__file__).resolve().parents[2] / "eval" / "reports"


class Accuracy(BaseModel):
    accuracy: str
    correct: int
    n: int


class EvalSummary(BaseModel):
    status: Literal["ready", "pending"]
    date: str | None = None
    report_file: str | None = None
    claims: str | None = None  # which claim set, e.g. "dev"
    n: int | None = None
    verdict_accuracy: Accuracy | None = None
    citation_accuracy: Accuracy | None = None
    not_verifiable_recall: str | None = None
    per_class: dict[str, dict[str, Any]] | None = None
    git_sha: str | None = None


PENDING = EvalSummary(status="pending")


def _load(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logger.warning("eval summary: unreadable report %s", path.name)
        return None
    return data if isinstance(data, dict) else None


def latest_summary(reports_dir: Path = DEFAULT_REPORTS_DIR) -> EvalSummary:
    """The newest real (non-synthetic) report's headline metrics, or PENDING."""
    if not reports_dir.is_dir():
        return PENDING
    named = sorted(
        (match.group(1), path.name, path)
        for path in reports_dir.glob("*.json")
        if (match := REPORT_NAME.match(path.name)) is not None
    )
    for date, name, path in reversed(named):  # newest first; same date: name order
        report = _load(path)
        if report is None or report.get("synthetic", True) is not False:
            continue
        overall = report["metrics"]["overall"]
        run = report.get("run", {})
        return EvalSummary(
            status="ready",
            date=date,
            report_file=f"eval/reports/{name}",
            claims=run.get("claims"),
            n=overall["n"],
            verdict_accuracy=Accuracy(**overall["verdict_accuracy"]),
            citation_accuracy=Accuracy(**overall["citations"]),
            not_verifiable_recall=overall.get("not_verifiable_recall"),
            per_class=overall.get("per_class"),
            git_sha=run.get("git_sha"),
        )
    return PENDING
