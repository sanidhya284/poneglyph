"""The /check pipeline: one pasted claim in, one response out (P17, ADR 0030).

    cache lookup → extract → resolve (match) → rows_for → decide → evidence → explain
    → citations → query_log (hash only) → cache store

What leaves this module never contains the pasted text or an extracted free-text field
(metric, place, period): `understood_as` and the citations hold canonical values from our own
data (rule 9, ADR 0030). The verdict comes only from the engine (rule 1).
"""

import hashlib
import time
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from poneglyph.config import Settings, tolerance_config
from poneglyph.db.models import VERDICTS, Observation, QueryLog, ResponseCache, Source
from poneglyph.db.observations import rows_for
from poneglyph.explain.evidence import build_evidence
from poneglyph.explain.templates import UNIT_WORDING_NOTE, indicator_name
from poneglyph.explain.writer import EXPLAIN_PROMPT_VERSION, ExplanationWriter
from poneglyph.extract import TrackedExtractor
from poneglyph.extract.claim import Claim
from poneglyph.extract.llm_extractor import PROMPT_VERSION as EXTRACT_PROMPT_VERSION
from poneglyph.llm.provider import Usage
from poneglyph.match.matcher import AliasMatcher, resolve
from poneglyph.match.period import canonical_period
from poneglyph.match.types import MatchStatus, MetricMatch, PlaceMatch
from poneglyph.verdict.engine import decide
from poneglyph.verdict.framing import describe
from poneglyph.verdict.types import ReasonCode, Row, Verdict


class Citation(BaseModel):
    source_file: str | None  # the manifest path of the source file, e.g. plfs/...ur.json
    publisher: str
    title: str
    url: str
    release_label: str
    report_table: str | None
    report_page: int | None
    period: str
    place: str
    definition: str
    value: str


class UnderstoodAs(BaseModel):
    """How the claim was understood, in canonical values only (never extracted text)."""

    indicator: str | None
    geography: str | None
    period: str | None
    sex: str | None
    sector: str | None
    activity_measure: str | None
    age_group: str | None
    # The matched breakdown(s) as stored, e.g. "social group: scheduled tribe" (ADR 0041).
    group: str | None = None
    value: str | None
    unit: str | None
    approximate: bool
    comparison: str | None


class CheckResponse(BaseModel):
    verdict: str
    reason: str
    rule: str | None
    explanation: str
    explanation_source: str
    matched_definition: str | None
    unit_note: str | None
    citations: list[Citation]
    understood_as: UnderstoodAs
    cached: bool = False


@dataclass(frozen=True)
class Pipeline:
    extractor: TrackedExtractor
    writer: ExplanationWriter
    settings: Settings
    provider: str
    model: str


def group_label(metric: MetricMatch | None) -> str | None:
    """The matched breakdown(s) as stored, for `understood_as.group` (ADR 0041), e.g.
    "social group: scheduled tribe". Canonical labels only, never the extracted text."""
    if metric is None or not metric.breakdowns:
        return None
    return "; ".join(
        f"{ref.type.value.replace('_', ' ')}: {ref.value or 'any'}" for ref in metric.breakdowns
    )


def claim_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def data_fingerprint(session: Session) -> str:
    """Changes whenever observations or sources are added (a new ingest or a revision)."""
    max_obs = session.scalar(select(func.coalesce(func.max(Observation.id), 0)))
    sources = session.scalar(select(func.count()).select_from(Source))
    return f"{max_obs}:{sources}"


def cache_key(session: Session, claim_sha256: str, pipeline: Pipeline) -> str:
    parts = [
        claim_sha256,
        EXTRACT_PROMPT_VERSION,
        EXPLAIN_PROMPT_VERSION,
        pipeline.provider,
        pipeline.model,
        data_fingerprint(session),
    ]
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def _citations(session: Session, rows: tuple[Row, ...]) -> list[Citation]:
    citations: list[Citation] = []
    for row in rows:
        source = session.get(Source, row.source_id)
        if source is None:
            continue
        citations.append(
            Citation(
                source_file=source.raw_path,
                publisher=source.publisher,
                title=source.title,
                url=source.url,
                release_label=source.release_label,
                report_table=row.report_table,
                report_page=row.report_page,
                period=row.period_label,
                place=row.geography_name,
                definition=describe(row),
                value=str(row.value),
            )
        )
    return citations


def log_query(
    session: Session,
    claim_sha256: str,
    outcome: str | None,
    reason: str,
    started: float,
    tokens_in: int = 0,
    tokens_out: int = 0,
    cost_usd: Decimal = Decimal(0),
) -> None:
    """Rule 9: the hash only, never the text."""
    session.add(
        QueryLog(
            claim_sha256=claim_sha256,
            verdict=outcome if outcome in VERDICTS else None,
            reason_code=reason,
            latency_ms=int((time.monotonic() - started) * 1000),
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=cost_usd,
        )
    )


@dataclass(frozen=True)
class PipelineResult:
    """Everything one claim produced (the eval harness reads all of it)."""

    claim: Claim
    metric: MetricMatch | None
    place: PlaceMatch | None
    verdict: Verdict
    response: CheckResponse
    usage: Usage


def evaluate_claim(session: Session, text: str, pipeline: Pipeline) -> PipelineResult:
    """extract → resolve → rows_for → decide → explain → citations. No cache and no query_log:
    /check (run_check) adds those; the eval harness calls this directly."""
    claim = pipeline.extractor.extract(text)
    resolution = resolve(claim, AliasMatcher.from_session(session))
    claim = resolution.claim
    metric, place = resolution.metric, resolution.place
    rows: list[Row] = []
    if metric is not None and metric.status is MatchStatus.HIT:
        periods = [
            label
            for label in (
                canonical_period(claim.period or ""),
                canonical_period(claim.baseline_period or ""),
            )
            if label is not None
        ]
        rows = rows_for(session, metric.indicators[0], periods)
    verdict: Verdict = decide(claim, metric, place, rows, tolerance_config(pipeline.settings))
    explanation = pipeline.writer.explain(claim, verdict, build_evidence(claim.value, verdict))

    geography = None
    if place is not None and place.status is MatchStatus.HIT:
        geography = place.geographies[0].name
    indicator = None
    if metric is not None and metric.status is MatchStatus.HIT:
        indicator = indicator_name(metric.indicators[0])
    response = CheckResponse(
        verdict=verdict.outcome.value,
        reason=verdict.reason.value,
        rule=verdict.rule.value if verdict.rule else None,
        explanation=explanation.text,
        explanation_source=explanation.source,
        matched_definition=verdict.matched_definition,
        unit_note=UNIT_WORDING_NOTE if verdict.reason is ReasonCode.UNIT_WORDING else None,
        citations=_citations(session, verdict.rows_used),
        understood_as=UnderstoodAs(
            indicator=indicator,
            geography=geography,
            period=canonical_period(claim.period or ""),
            sex=claim.sex.value if claim.sex else None,
            sector=claim.sector.value if claim.sector else None,
            activity_measure=claim.activity_measure.value if claim.activity_measure else None,
            age_group=claim.age_group.value if claim.age_group else None,
            group=group_label(metric),
            value=str(claim.value) if claim.value is not None else None,
            unit=claim.unit.value if claim.unit else None,
            approximate=claim.approximate,
            comparison=claim.comparison.value if claim.comparison else None,
        ),
    )
    usage = Usage()
    for part in (pipeline.extractor.last_usage, pipeline.writer.last_usage):
        usage.tokens_in += part.tokens_in
        usage.tokens_out += part.tokens_out
        usage.cost_usd += part.cost_usd
        usage.latency_ms += part.latency_ms
    return PipelineResult(claim, metric, place, verdict, response, usage)


def run_check(
    session: Session,
    text: str,
    pipeline: Pipeline,
    before_llm: Callable[[], None] | None = None,
) -> CheckResponse:
    """/check: cache lookup, evaluate_claim, query_log (hash only), cache store. LLM and budget
    errors propagate to the caller.

    `before_llm` runs after a cache miss, just before any model call; it may raise to refuse
    the request (the API's per-client daily cap, ADR 0034). Cache hits never call it."""
    started = time.monotonic()
    digest = claim_hash(text)
    key = cache_key(session, digest, pipeline)
    hit = session.scalar(select(ResponseCache).where(ResponseCache.cache_key == key))
    if hit is not None:
        response = CheckResponse.model_validate({**hit.response, "cached": True})
        log_query(session, digest, response.verdict, response.reason, started)
        return response

    if before_llm is not None:
        before_llm()
    result = evaluate_claim(session, text, pipeline)
    response = result.response
    log_query(
        session,
        digest,
        response.verdict,
        response.reason,
        started,
        tokens_in=result.usage.tokens_in,
        tokens_out=result.usage.tokens_out,
        cost_usd=result.usage.cost_usd,
    )
    session.add(
        ResponseCache(cache_key=key, claim_sha256=digest, response=response.model_dump(mode="json"))
    )
    return response
