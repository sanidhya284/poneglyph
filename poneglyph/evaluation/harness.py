"""The eval harness: `make eval` / `make eval-smoke` (P18, ADR 0006, ADR 0031).

Usage:
    python -m poneglyph.evaluation.harness (--split dev|test [--i-know] | --smoke | --claims DIR)
        [--limit N] [--extractor llm|rules] [--matcher alias] [--record [--cap-override N]]
        [--write-report]

For each claim file it runs the same pipeline as /check (poneglyph/pipeline.py
`evaluate_claim`, cache bypassed, nothing logged to query_log) and compares the outcome,
reason, misleading rule, extracted fields and citations with the expected ones. Metrics
(poneglyph/evaluation/metrics.py) are split overall / human / llm_assisted.

- Replay is the default: two replay runs give byte-identical reports (no timestamps; latency
  is the recorded model latency from the cassettes).
- `--record` makes live calls and saves cassettes. Before any call it estimates the run's
  neurons and refuses if that exceeds what is left of today's cap (the dev cap when
  PONEGLYPH_ENV=dev). The estimate uses the recorded p95 x 1.5 for a call type with at least
  10 recorded calls of the same purpose and model, else the worst case (ADR 0032); it prints
  which. The per-call BudgetGuard stays worst-case. `--cap-override N` is a deliberate one-off
  cap, recorded in eval_runs.
- `--split test` needs `--i-know` (the test split runs once, for final numbers; ADR 0006).
- Runs on eval/claims/synthetic-eval write reports only to eval/reports/synthetic/, marked
  "SYNTHETIC — not results".
- Every run writes one eval_runs row (git SHA, dataset and claim hashes, prompt versions,
  model, flags, wall-clock time).
"""

import argparse
import hashlib
import json
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from poneglyph.config import Settings, daily_neuron_cap, get_settings
from poneglyph.db.models import EvalRun, LlmCall, Source
from poneglyph.db.session import make_engine, make_sessionmaker
from poneglyph.evaluation import lock
from poneglyph.evaluation.claim_file import ClaimFile, EvidenceRef, ExpectedFields
from poneglyph.evaluation.field_accuracy import field_matches
from poneglyph.evaluation.metrics import UNSPECIFIED, WITH_EVIDENCE, ClaimResult, all_metrics
from poneglyph.evaluation.validate import (
    DEFAULT_MANIFEST,
    load_manifest_paths,
    read_smoke_list,
    validate_file,
)
from poneglyph.explain.writer import (
    EXPLAIN_PROMPT_VERSION,
    EXPLAIN_SYSTEM_PROMPT,
    ExplanationWriter,
)
from poneglyph.explain.writer import RETRY_NOTE as EXPLAIN_RETRY_NOTE
from poneglyph.extract.llm_extractor import PROMPT_VERSION as EXTRACT_PROMPT_VERSION
from poneglyph.extract.llm_extractor import (
    RETRY_NOTE,
    SYSTEM_PROMPT,
    build_llm_extractor,
    user_content,
)
from poneglyph.extract.rules_extractor import build_rules_extractor
from poneglyph.llm.budget import BudgetGuard, estimate_max_neurons
from poneglyph.llm.factory import build_llm
from poneglyph.llm.pricing import neurons_for
from poneglyph.llm.record_replay import Mode
from poneglyph.match.matcher import AliasMatcher
from poneglyph.match.normalise import normalise_name
from poneglyph.match.period import canonical_period
from poneglyph.match.types import MatchStatus
from poneglyph.pipeline import Pipeline, evaluate_claim
from poneglyph.verdict.types import Outcome, Row, Verdict

CLAIMS_DIR = Path("eval/claims")
REPORTS_DIR = Path("eval/reports")
SYNTHETIC_FOLDER = "synthetic-eval"
SYNTHETIC_REPORTS = "synthetic"
SYNTHETIC_BANNER = "SYNTHETIC — not results"
# Generous upper bound on the explanation's input (canonical values and labelled evidence).
EXPLAIN_INPUT_CHARS_WORST_CASE = 4_000


class HarnessError(Exception):
    """The run can't start (bad flags, no claims, invalid files, over the neuron cap)."""


@dataclass(frozen=True)
class ClaimSet:
    label: str  # dev | test | smoke | synthetic-eval | a folder name
    claims: list[ClaimFile]
    files: list[Path]
    synthetic: bool


# --- choosing claims ---------------------------------------------------------------------


def load_claims(paths: list[Path], manifest: Path) -> list[ClaimFile]:
    manifest_paths = load_manifest_paths(manifest)
    claims: list[ClaimFile] = []
    for path in paths:
        claim, errors = validate_file(path, manifest_paths)
        if claim is None or errors:
            raise HarnessError(f"{path} is not valid: {errors}; run `make validate-claims`")
        claims.append(claim)
    return claims


def claim_paths(folder: Path) -> list[Path]:
    return sorted([*folder.glob("*.yaml"), *folder.glob("*.yml")])


def choose_claims(
    split: str | None,
    claims_dir: Path | None,
    smoke: bool,
    i_know: bool,
    limit: int | None,
    root: Path = CLAIMS_DIR,
    manifest: Path = DEFAULT_MANIFEST,
) -> ClaimSet:
    chosen = [split is not None, claims_dir is not None, smoke]
    if chosen.count(True) != 1:
        raise HarnessError("choose exactly one of --split, --smoke or --claims")
    if smoke:
        ids = read_smoke_list(root)
        if not ids:
            raise HarnessError("the smoke list (eval/claims/smoke.txt) is empty: no dev claims yet")
        paths = [root / "dev" / f"{claim_id}.yaml" for claim_id in ids]
        label, synthetic = "smoke", False
    elif claims_dir is not None:
        paths = claim_paths(claims_dir)
        label, synthetic = claims_dir.name, claims_dir.name == SYNTHETIC_FOLDER
    else:
        assert split is not None
        if split == "test" and not i_know:
            raise HarnessError(
                "the test split runs once, for final numbers (ADR 0006); add --i-know"
            )
        if split == "test" and lock.check():
            raise HarnessError("the test set isn't locked as it is: " + "; ".join(lock.check()))
        paths = claim_paths(root / split)
        label, synthetic = split, False
    if limit is not None:
        paths = paths[:limit]
    if not paths:
        raise HarnessError(f"no claims to run in {label}: no dev claims yet?")
    return ClaimSet(label, load_claims(paths, manifest), paths, synthetic)


# --- provenance --------------------------------------------------------------------------


def git_info() -> tuple[str, bool]:
    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    dirty = bool(
        subprocess.run(
            ["git", "status", "--porcelain"], capture_output=True, text=True, check=True
        ).stdout.strip()
    )
    return sha, dirty


def dataset_hashes(manifest: Path = DEFAULT_MANIFEST) -> dict[str, str]:
    entries = json.loads(manifest.read_text(encoding="utf-8"))
    return {str(entry["path"]): str(entry["sha256"]) for entry in entries}


def claims_hash(files: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in sorted(files):
        digest.update(path.name.encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


# --- pipeline and the record pre-flight ------------------------------------------------------


def build_pipeline(settings: Settings, extractor: str, mode: Mode) -> Pipeline:
    if extractor == "rules":
        chosen: Any = build_rules_extractor(settings)
    else:
        chosen = build_llm_extractor(settings, purpose="eval", mode=mode)
    writer = ExplanationWriter(
        build_llm(settings, purpose="eval_explain", mode=mode), settings.explain_max_tokens
    )
    return Pipeline(chosen, writer, settings, settings.llm_provider, settings.llm_model)


def worst_extraction(settings: Settings, claim: ClaimFile) -> Decimal:
    """One claim's extraction at its worst: both attempts, every output token used."""
    chars = len(SYSTEM_PROMPT) + len(RETRY_NOTE) + len(user_content(claim.text))
    one = estimate_max_neurons(
        settings.llm_provider, settings.llm_model, chars, settings.extract_max_tokens
    )
    return 2 * (one or Decimal(0))


def worst_explanation(settings: Settings) -> Decimal:
    """One explanation at its worst: both attempts, every output token used."""
    chars = len(EXPLAIN_SYSTEM_PROMPT) + len(EXPLAIN_RETRY_NOTE) + EXPLAIN_INPUT_CHARS_WORST_CASE
    one = estimate_max_neurons(
        settings.llm_provider, settings.llm_model, chars, settings.explain_max_tokens
    )
    return 2 * (one or Decimal(0))


def worst_case_neurons(settings: Settings, claims: list[ClaimFile], extractor: str) -> Decimal:
    """Every call at its worst: each claim's extraction and explanation, each with its retry."""
    total = len(claims) * worst_explanation(settings)
    if extractor == "llm":
        total += sum((worst_extraction(settings, c) for c in claims), Decimal(0))
    return total


# Pre-flight estimate (ADR 0032): with enough recorded calls of the same purpose and model, use
# their p95 neurons times a margin; otherwise the worst case. The runtime BudgetGuard always
# stays worst-case: it protects the live quota call by call.
MIN_RECORDED_CALLS = 10
EMPIRICAL_MARGIN = Decimal("1.5")
EVAL_PURPOSES = {"extraction": "eval", "explanation": "eval_explain"}


def recorded_p95(
    sessions: sessionmaker[Session], provider: str, model: str, purpose: str
) -> tuple[Decimal, int] | None:
    """p95 (nearest rank) of the recorded neurons for this purpose and model, with the number
    of calls, or None if fewer than MIN_RECORDED_CALLS calls are recorded."""
    with sessions() as session:
        values = sorted(
            v
            for v in session.scalars(
                select(LlmCall.neurons).where(
                    LlmCall.provider == provider,
                    LlmCall.model == model,
                    LlmCall.purpose == purpose,
                    LlmCall.neurons.is_not(None),
                )
            )
            if v is not None
        )
    if len(values) < MIN_RECORDED_CALLS:
        return None
    rank = max(1, -(-95 * len(values) // 100))
    return values[rank - 1], len(values)


def estimate_run_neurons(
    settings: Settings, claims: list[ClaimFile], extractor: str, sessions: sessionmaker[Session]
) -> tuple[Decimal, list[str]]:
    """The pre-flight estimate for a --record run, and one line per call type saying which
    method was used (recorded p95 x 1.5, or the worst case)."""
    total = Decimal(0)
    worst_by_kind = {
        "extraction": sum((worst_extraction(settings, c) for c in claims), Decimal(0)),
        "explanation": len(claims) * worst_explanation(settings),
    }
    lines: list[str] = []
    for kind, purpose in EVAL_PURPOSES.items():
        if kind == "extraction" and extractor != "llm":
            continue
        recorded = recorded_p95(sessions, settings.llm_provider, settings.llm_model, purpose)
        if recorded is None:
            amount = worst_by_kind[kind]
            lines.append(
                f"{kind}: worst case {amount:,.0f} neurons (fewer than {MIN_RECORDED_CALLS} "
                f"recorded '{purpose}' calls for this model)"
            )
        else:
            p95, count = recorded
            amount = p95 * EMPIRICAL_MARGIN * len(claims)
            lines.append(
                f"{kind}: recorded p95 {p95:,.1f} x {EMPIRICAL_MARGIN} x {len(claims)} claims = "
                f"{amount:,.0f} neurons (from {count} recorded '{purpose}' calls)"
            )
        total += amount
    return total, lines


def preflight(
    settings: Settings, needed: Decimal, cap_override: int | None, used_today: Decimal
) -> str:
    """Refuse a --record run whose estimate could pass today's remaining neuron cap."""
    cap = Decimal(cap_override if cap_override is not None else daily_neuron_cap(settings))
    remaining = cap - used_today
    line = (
        f"estimate for this run: {needed:,.0f} neurons; today's cap {cap:,.0f}, used "
        f"{used_today:,.1f}, left {remaining:,.1f}"
        + (" (--cap-override)" if cap_override is not None else "")
    )
    if needed > remaining:
        raise HarnessError(f"refused before any call: {line}")
    return line


# --- comparing results -----------------------------------------------------------------------


def _breakdown_label(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.split(".", 1)[1] if value[:1].isdigit() and "." in value else value
    return normalise_name(text)


def citation_correct(
    claim: ClaimFile, verdict: Verdict, matcher: AliasMatcher, source_paths: dict[int, str]
) -> bool | None:
    """The rows the verdict rests on match the expected evidence: place, period, the four
    dimensions, breakdown and source file (ADR 0031). Two rows for MISLEADING.

    A SUPPORTED verdict is scored on the row the claim matched, its last row (ADR 0043): the
    engine cites F first and then the accepted alternative it matched (CWS, age 15+), and a
    claim file names the row that supports the claim."""
    if claim.expected_verdict.value not in WITH_EVIDENCE:
        return None
    needed = 2 if claim.expected_verdict.value == "MISLEADING_WITHOUT_CONTEXT" else 1
    rows = verdict.rows_used
    if verdict.outcome is Outcome.SUPPORTED and rows:
        rows = (rows[-1],)
    if len(rows) < needed or len(claim.expected_evidence) < needed:
        return False
    for row, expected in zip(rows[:needed], claim.expected_evidence[:needed], strict=True):
        if not _row_matches(row, expected, matcher, source_paths):
            return False
    return True


def _row_matches(
    row: Row, expected: EvidenceRef, matcher: AliasMatcher, source_paths: dict[int, str]
) -> bool:
    place = matcher.match_place(expected.place)
    if place.status is not MatchStatus.HIT or place.geographies[0].id != row.geography_id:
        return False
    period = canonical_period(expected.period) or expected.period
    if period != row.period_label:
        return False
    for dimension in ("sex", "sector", "activity_measure", "age_group"):
        wanted = getattr(expected, dimension)
        if wanted is not None and wanted != getattr(row, dimension):
            return False
    if _breakdown_label(expected.breakdown) != _breakdown_label(row.breakdown_value):
        return False
    return bool(source_paths.get(row.source_id) == expected.source)


def field_results(expected: ExpectedFields, extracted: Any) -> dict[str, bool]:
    return {
        name: field_matches(name, getattr(expected, name), getattr(extracted, name))
        for name in ExpectedFields.model_fields
    }


# --- running ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class RunOutput:
    report: dict[str, Any]
    markdown: str
    report_path: Path | None


def report_dir(reports_root: Path, synthetic: bool) -> Path:
    """Synthetic-eval runs write only under synthetic/; nothing else writes there."""
    return reports_root / SYNTHETIC_REPORTS if synthetic else reports_root


def run(
    claim_set: ClaimSet,
    settings: Settings,
    extractor: str = "llm",
    matcher_kind: str = "alias",
    record: bool = False,
    cap_override: int | None = None,
    write_report: bool = False,
    reports_root: Path = REPORTS_DIR,
    echo: Any = print,
) -> RunOutput:
    started_at = datetime.now(UTC)
    started = time.monotonic()
    if matcher_kind != "alias":
        raise HarnessError("only --matcher alias exists so far")
    mode = Mode.RECORD if record else Mode(settings.llm_mode)
    if cap_override is not None:
        if not record:
            raise HarnessError("--cap-override only applies to --record runs")
        settings = settings.model_copy(
            update={"cf_daily_neuron_cap": cap_override, "cf_daily_neuron_cap_dev": cap_override}
        )
    engine = make_engine(settings)
    sessions = make_sessionmaker(engine)
    try:
        if record:
            needed, method_lines = estimate_run_neurons(
                settings, claim_set.claims, extractor, sessions
            )
            for line in method_lines:
                echo(line)
            used = BudgetGuard(sessions, Decimal(str(settings.llm_daily_budget_usd))).neurons_today(
                settings.llm_provider
            )
            echo(preflight(settings, needed, cap_override, used))
        pipeline = build_pipeline(settings, extractor, mode)
        results: list[ClaimResult] = []
        with sessions() as session:
            matcher = AliasMatcher.from_session(session)
            source_paths = {
                source_id: path or ""
                for source_id, path in session.execute(select(Source.id, Source.raw_path))
            }
            for claim in claim_set.claims:
                outcome = evaluate_claim(session, claim.text, pipeline)
                session.rollback()  # the eval never writes through the pipeline
                usage = outcome.usage
                results.append(
                    ClaimResult(
                        id=claim.id,
                        phrasing=claim.phrasing.value,
                        constructed=(claim.constructed.value if claim.constructed else UNSPECIFIED),
                        expected=claim.expected_verdict.value,
                        actual=outcome.verdict.outcome.value,
                        reason=outcome.verdict.reason.value,
                        expected_rule=(
                            claim.expected_misleading_rule.value
                            if claim.expected_misleading_rule
                            else None
                        ),
                        actual_rule=outcome.verdict.rule.value if outcome.verdict.rule else None,
                        fields=field_results(claim.expected_fields, outcome.claim),
                        citation_correct=citation_correct(
                            claim, outcome.verdict, matcher, source_paths
                        ),
                        explanation_source=outcome.response.explanation_source,
                        latency_ms=usage.latency_ms,
                        tokens_in=usage.tokens_in,
                        tokens_out=usage.tokens_out,
                        neurons=neurons_for(
                            settings.llm_provider,
                            settings.llm_model,
                            usage.tokens_in,
                            usage.tokens_out,
                        ),
                        cost_usd=usage.cost_usd,
                    )
                )
        git_sha, git_dirty = git_info()
        prompt_versions = {
            "extract": EXTRACT_PROMPT_VERSION if extractor == "llm" else "rules",
            "explain": EXPLAIN_PROMPT_VERSION,
        }
        metrics = all_metrics(results)
        report: dict[str, Any] = {
            "synthetic": claim_set.synthetic,
            "run": {
                "claims": claim_set.label,
                "n_claims": len(results),
                "extractor": extractor,
                "matcher": matcher_kind,
                "provider": settings.llm_provider,
                "model": settings.llm_model,
                "mode": mode.value,
                "git_sha": git_sha,
                "git_dirty": git_dirty,
                "prompt_versions": prompt_versions,
                "dataset_hashes": dataset_hashes(),
                "claims_hash": claims_hash(claim_set.files),
            },
            "metrics": metrics,
            "claims": [_claim_json(r) for r in results],
        }
        markdown = render_markdown(report)
        path: Path | None = None
        if write_report:
            folder = report_dir(reports_root, claim_set.synthetic)
            folder.mkdir(parents=True, exist_ok=True)
            stem = (
                f"{started_at.date().isoformat()}-eval-{claim_set.label}-{extractor}-"
                f"{settings.llm_provider}"
            )
            path = folder / f"{stem}.json"
            path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            (folder / f"{stem}.md").write_text(markdown, encoding="utf-8")
        overall = str(metrics["overall"]["verdict_accuracy"]["accuracy"])
        hash_of_claims = claims_hash(claim_set.files)
        with sessions.begin() as session:
            session.add(
                EvalRun(
                    started_at=started_at,
                    wall_seconds=Decimal(str(round(time.monotonic() - started, 3))),
                    git_sha=git_sha,
                    git_dirty=git_dirty,
                    split=claim_set.label,
                    synthetic=claim_set.synthetic,
                    claims_hash=hash_of_claims,
                    dataset_hashes=dataset_hashes(),
                    prompt_versions=prompt_versions,
                    provider=settings.llm_provider,
                    model=settings.llm_model,
                    extractor=extractor,
                    matcher=matcher_kind,
                    mode=mode.value,
                    n_claims=len(results),
                    verdict_accuracy=None if overall == "n/a" else Decimal(overall),
                    cap_override=cap_override,
                    report_path=str(path) if path else None,
                )
            )
        return RunOutput(report, markdown, path)
    finally:
        engine.dispose()


def _claim_json(result: ClaimResult) -> dict[str, Any]:
    data = asdict(result)
    data["neurons"] = str(result.neurons) if result.neurons is not None else None
    data["cost_usd"] = str(result.cost_usd)
    return data


# --- markdown ----------------------------------------------------------------------------------


def render_markdown(report: dict[str, Any]) -> str:
    run_info = report["run"]
    lines: list[str] = []
    if report["synthetic"]:
        lines += [SYNTHETIC_BANNER, ""]
    lines += [
        f"# Eval: {run_info['claims']} ({run_info['extractor']} extractor, "
        f"{run_info['provider']} {run_info['model']}, {run_info['mode']})",
        "",
        f"- Claims: {run_info['n_claims']}; matcher: {run_info['matcher']}",
        f"- Git: `{run_info['git_sha']}`"
        + (" (uncommitted changes)" if run_info["git_dirty"] else ""),
        f"- Prompts: extract `{run_info['prompt_versions']['extract']}`, explain "
        f"`{run_info['prompt_versions']['explain']}`",
        f"- Claim files hash: `{run_info['claims_hash']}`",
        "- Datasets: "
        + ", ".join(f"`{p}` ({h[:12]}…)" for p, h in sorted(run_info["dataset_hashes"].items())),
        "- Latency is the recorded model latency (deterministic in replay).",
        "",
    ]
    for group, metrics in report["metrics"].items():
        lines += _group_markdown(group, metrics)
    lines += [
        "## Claims",
        "",
        "| Claim | Phrasing | Constructed | Expected | Actual | Reason | Rule | Citation "
        "| Explanation |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for claim in report["claims"]:
        citation = {True: "ok", False: "wrong", None: "—"}[claim["citation_correct"]]
        lines.append(
            f"| {claim['id']} | {claim['phrasing']} | {claim['constructed']} "
            f"| {claim['expected']} | {claim['actual']} "
            f"| {claim['reason']} | {claim['actual_rule'] or '—'} | {citation} "
            f"| {claim['explanation_source']} |"
        )
    return "\n".join(lines) + "\n"


def _group_markdown(group: str, m: dict[str, Any]) -> list[str]:
    lines = [f"## {group} (n = {m['n']})", ""]
    va = m["verdict_accuracy"]
    lines += [
        f"- Verdict accuracy: {va['correct']}/{va['n']} ({va['accuracy']})",
        f"- NOT_VERIFIABLE recall: {m['not_verifiable_recall']}",
        f"- Citations correct: {m['citations']['correct']}/{m['citations']['n']} "
        f"({m['citations']['accuracy']})",
        f"- Misleading rule correct: {m['misleading_rule']['correct']}/"
        f"{m['misleading_rule']['n']} ({m['misleading_rule']['accuracy']})",
        f"- Explanation template fallbacks: {m['explanation_template_fallback']['count']}/"
        f"{m['explanation_template_fallback']['n']} "
        f"({m['explanation_template_fallback']['rate']})",
        f"- Latency (recorded) p50 / p95: {m['latency_ms']['p50']} / {m['latency_ms']['p95']} ms",
        f"- Neurons: {m['neurons']['total']} total, {m['neurons']['per_claim']} per claim",
        f"- Cost: ${m['cost_usd']['total']} total, ${m['cost_usd']['per_claim']} per claim",
        "",
        "Per class (raw counts):",
        "",
        "| Class | TP | FP | FN | Precision | Recall |",
        "|---|---|---|---|---|---|",
    ]
    for name, c in m["per_class"].items():
        lines.append(
            f"| {name} | {c['tp']} | {c['fp']} | {c['fn']} | {c['precision']} | {c['recall']} |"
        )
    outcomes = list(m["confusion"])
    lines += [
        "",
        "Confusion matrix (rows: expected, columns: actual):",
        "",
        "| Expected \\ actual | " + " | ".join(outcomes) + " |",
        "|---|" + "---|" * len(outcomes),
    ]
    for expected, row in m["confusion"].items():
        lines.append(f"| {expected} | " + " | ".join(str(row[o]) for o in outcomes) + " |")
    lines += ["", "Field accuracy:", "", "| Field | Correct | Accuracy |", "|---|---|---|"]
    for name, f in m["fields"].items():
        lines.append(f"| {name} | {f['correct']}/{f['n']} | {f['accuracy']} |")
    lines.append("")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    choose = parser.add_mutually_exclusive_group(required=True)
    choose.add_argument("--split", choices=["dev", "test"])
    choose.add_argument("--smoke", action="store_true", help="the ids in eval/claims/smoke.txt")
    choose.add_argument("--claims", type=Path, help="a claims folder, e.g. synthetic-eval")
    parser.add_argument("--i-know", action="store_true", help="required for --split test")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--extractor", choices=["llm", "rules"], default="llm")
    parser.add_argument("--matcher", choices=["alias"], default="alias")
    parser.add_argument("--record", action="store_true", help="live calls, saved as cassettes")
    parser.add_argument("--cap-override", type=int, help="a one-off neuron cap for --record")
    parser.add_argument("--write-report", action="store_true")
    args = parser.parse_args(argv)
    try:
        claim_set = choose_claims(args.split, args.claims, args.smoke, args.i_know, args.limit)
        output = run(
            claim_set,
            get_settings(),
            extractor=args.extractor,
            matcher_kind=args.matcher,
            record=args.record,
            cap_override=args.cap_override,
            write_report=args.write_report,
        )
    except HarnessError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(output.markdown)
    if output.report_path:
        print(f"report written to {output.report_path} (and .md)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
