"""SQLAlchemy 2 ORM models: the single source of truth for the schema (see ADR 0010).

Migrations in poneglyph/db/migrations are generated from these and reviewed by hand.
`observations` is append-only: database triggers reject UPDATE, DELETE and TRUNCATE.
"""

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    Numeric,
    Table,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from poneglyph.dimensions import (
    ActivityMeasure,
    AgeGroup,
    BreakdownType,
    Indicator,
    Sector,
    Sex,
)

# Predictable constraint/index names, so later migrations can refer to them by name.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

GEOGRAPHY_LEVELS = ("national", "state", "ut", "district")
VERDICTS = ("SUPPORTED", "CONTRADICTED", "MISLEADING_WITHOUT_CONTEXT", "NOT_VERIFIABLE")

# Minimal guard for alias tables; the full normaliser lives in Python (match/).
ALIAS_NORMALISED_SQL = "alias <> '' AND alias = lower(alias) AND alias = btrim(alias)"


def _in_list(column: str, values: tuple[str, ...]) -> str:
    """SQL fragment `column IN ('a', 'b')` for CHECK constraints (constant values only)."""
    quoted = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({quoted})"


def _values(enum: type[StrEnum]) -> tuple[str, ...]:
    """All values of a dimension enum, for CHECK constraints."""
    return tuple(member.value for member in enum)


class Base(DeclarativeBase):
    """Declarative base with the project's naming convention."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Source(Base):
    """One downloaded file (a release), identified by its SHA-256."""

    __tablename__ = "sources"
    __table_args__ = (CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="sha256_hex"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    publisher: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text)
    licence_text: Mapped[str] = mapped_column(Text)
    release_label: Mapped[str] = mapped_column(Text)
    original_filename: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(CHAR(64), unique=True)
    # When the file was downloaded; supplied by ingestion, so no default.
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)
    # Where the file lives under data/raw (the manifest "path"). One path = one file, so a
    # different file at the same path is refused at registration (migration 0002).
    raw_path: Mapped[str | None] = mapped_column(Text, unique=True)


class Series(Base):
    """One metric (definition, unit, population), spanning many releases.

    No source link here: a series spans several source files, so provenance is
    per observation (observations.source_id). See ADR 0010.
    """

    __tablename__ = "series"
    __table_args__ = (
        CheckConstraint(
            f"indicator IS NULL OR {_in_list('indicator', _values(Indicator))}",
            name="indicator_allowed",
        ),
        CheckConstraint(
            "activity_measure IS NULL OR "
            + _in_list("activity_measure", (ActivityMeasure.PS_SS, ActivityMeasure.CWS)),
            name="activity_measure_allowed",
        ),
        CheckConstraint(
            f"age_group IS NULL OR {_in_list('age_group', _values(AgeGroup))}",
            name="age_group_allowed",
        ),
        CheckConstraint(f"sex IS NULL OR {_in_list('sex', _values(Sex))}", name="sex_allowed"),
        CheckConstraint(
            f"sector IS NULL OR {_in_list('sector', _values(Sector))}", name="sector_allowed"
        ),
        CheckConstraint(
            f"breakdown_type IS NULL OR {_in_list('breakdown_type', _values(BreakdownType))}",
            name="breakdown_type_allowed",
        ),
        CheckConstraint(
            "(breakdown_type IS NULL) = (breakdown_value IS NULL)", name="breakdown_pair"
        ),
        # ADR 0020: one series per dimension combination. NULLS NOT DISTINCT so a missing
        # breakdown counts as a value; partial, so series without dimensions don't collide.
        Index(
            "uq_series_dimensions",
            "indicator",
            "activity_measure",
            "age_group",
            "sex",
            "sector",
            "breakdown_type",
            "breakdown_value",
            unique=True,
            postgresql_nulls_not_distinct=True,
            postgresql_where=text("indicator IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    code: Mapped[str] = mapped_column(Text, unique=True)  # readable label, never parsed
    name: Mapped[str] = mapped_column(Text)
    unit: Mapped[str] = mapped_column(Text)
    definition_text: Mapped[str] = mapped_column(Text)
    population: Mapped[str | None] = mapped_column(Text)
    method_notes: Mapped[str | None] = mapped_column(Text)
    # Dimensions as columns (ADR 0020). Nullable so other datasets can omit them.
    indicator: Mapped[str | None] = mapped_column(Text)
    activity_measure: Mapped[str | None] = mapped_column(Text)
    age_group: Mapped[str | None] = mapped_column(Text)
    sex: Mapped[str | None] = mapped_column(Text)
    sector: Mapped[str | None] = mapped_column(Text)
    breakdown_type: Mapped[str | None] = mapped_column(Text)
    breakdown_value: Mapped[str | None] = mapped_column(Text)


class Geography(Base):
    """A place: the nation, a state, a union territory or a district."""

    __tablename__ = "geographies"
    __table_args__ = (
        CheckConstraint(_in_list("level", GEOGRAPHY_LEVELS), name="level_allowed"),
        # Only the national row has no parent.
        CheckConstraint("(level = 'national') = (parent_id IS NULL)", name="parent_matches_level"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    code: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    level: Mapped[str] = mapped_column(Text)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("geographies.id", ondelete="RESTRICT"))


class GeographyAlias(Base):
    """Another (normalised) name for a geography, e.g. an old spelling."""

    __tablename__ = "geography_aliases"
    __table_args__ = (CheckConstraint(ALIAS_NORMALISED_SQL, name="alias_normalised"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    alias: Mapped[str] = mapped_column(Text, unique=True)
    geography_id: Mapped[int] = mapped_column(ForeignKey("geographies.id", ondelete="RESTRICT"))


class Observation(Base):
    """One published value. Append-only: a revision is a new row with revision + 1."""

    __tablename__ = "observations"
    __table_args__ = (
        UniqueConstraint(
            "series_id",
            "geography_id",
            "period_start",
            "period_end",
            "revision",
            # Explicit name: the convention would exceed Postgres's 63-character limit.
            name="uq_observations_natural_key",
        ),
        CheckConstraint("period_end >= period_start", name="period_order"),
        CheckConstraint("std_error IS NULL OR std_error >= 0", name="std_error_non_negative"),
        CheckConstraint(
            "(ci_low IS NULL AND ci_high IS NULL)"
            " OR (ci_low IS NOT NULL AND ci_high IS NOT NULL AND ci_low <= ci_high)",
            name="ci_bounds",
        ),
        CheckConstraint("revision >= 1", name="revision_positive"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    series_id: Mapped[int] = mapped_column(ForeignKey("series.id", ondelete="RESTRICT"))
    geography_id: Mapped[int] = mapped_column(ForeignKey("geographies.id", ondelete="RESTRICT"))
    # The file this row was read from (a revision cites its own file).
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="RESTRICT"))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    period_label: Mapped[str] = mapped_column(Text)
    # NUMERIC without precision/scale: stored exactly as the source printed it. Never float.
    value: Mapped[Decimal] = mapped_column(Numeric)
    std_error: Mapped[Decimal | None] = mapped_column(Numeric)
    ci_low: Mapped[Decimal | None] = mapped_column(Numeric)
    ci_high: Mapped[Decimal | None] = mapped_column(Numeric)
    source_table: Mapped[str] = mapped_column(Text)
    locator: Mapped[str] = mapped_column(Text)
    # Second locator (P08): the report page the value is printed on, so users can check it.
    report_page: Mapped[int | None] = mapped_column(Integer)  # PDF page number
    report_page_label: Mapped[str | None] = mapped_column(Text)  # printed page, e.g. "A-77"
    revision: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class MetricAlias(Base):
    """A normalised wording that maps to a series. Embedding column comes in P15."""

    __tablename__ = "metric_aliases"
    __table_args__ = (CheckConstraint(ALIAS_NORMALISED_SQL, name="alias_normalised"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    alias: Mapped[str] = mapped_column(Text, unique=True)
    series_id: Mapped[int] = mapped_column(ForeignKey("series.id", ondelete="RESTRICT"))
    added_by: Mapped[str] = mapped_column(Text)


# Who added an indicator alias (ADR 0027): from the data itself, or a synonym the user
# approved. Aliases from eval-claim wording are never added without approval.
ALIAS_SOURCES = ("plfs_data", "user_approved")


class IndicatorAlias(Base):
    """A normalised wording for an indicator (ADR 0027). Unique per (alias, indicator), so a
    wording that fits two indicators is kept for both and matching reports it as ambiguous."""

    __tablename__ = "indicator_aliases"
    __table_args__ = (
        CheckConstraint(ALIAS_NORMALISED_SQL, name="alias_normalised"),
        CheckConstraint(_in_list("indicator", _values(Indicator)), name="indicator_allowed"),
        CheckConstraint(_in_list("added_by", ALIAS_SOURCES), name="added_by_allowed"),
        UniqueConstraint("alias", "indicator"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    alias: Mapped[str] = mapped_column(Text)
    indicator: Mapped[str] = mapped_column(Text)
    added_by: Mapped[str] = mapped_column(Text)


class BreakdownAlias(Base):
    """A normalised wording for a stored breakdown label (ADR 0028), e.g. "muslim" → religion
    "Islam". Only user-approved synonyms; the labels themselves are matched from `series`."""

    __tablename__ = "breakdown_aliases"
    __table_args__ = (
        CheckConstraint(ALIAS_NORMALISED_SQL, name="alias_normalised"),
        CheckConstraint(
            _in_list("breakdown_type", _values(BreakdownType)), name="breakdown_type_allowed"
        ),
        CheckConstraint(_in_list("added_by", ALIAS_SOURCES), name="added_by_allowed"),
        UniqueConstraint("alias", "breakdown_type", "breakdown_value"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    alias: Mapped[str] = mapped_column(Text)
    breakdown_type: Mapped[str] = mapped_column(Text)
    # The label exactly as stored in series.breakdown_value.
    breakdown_value: Mapped[str] = mapped_column(Text)
    added_by: Mapped[str] = mapped_column(Text)


class ResponseCache(Base):
    """A stored /check response (ADR 0030), keyed by the claim's hash plus everything that can
    change the answer. Holds no claim text and no extracted free-text field (rule 9)."""

    __tablename__ = "response_cache"
    __table_args__ = (
        CheckConstraint("cache_key ~ '^[0-9a-f]{64}$'", name="cache_key_hex"),
        CheckConstraint("claim_sha256 ~ '^[0-9a-f]{64}$'", name="claim_sha256_hex"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    cache_key: Mapped[str] = mapped_column(CHAR(64), unique=True)
    claim_sha256: Mapped[str] = mapped_column(CHAR(64))
    response: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EvalRun(Base):
    """One eval harness run (P18, ADR 0031): what was run, on which data and prompts, and the
    headline result. The full per-claim results live in the report file."""

    __tablename__ = "eval_runs"
    __table_args__ = (
        CheckConstraint("n_claims >= 0", name="n_claims_non_negative"),
        CheckConstraint("mode IN ('replay', 'record', 'live')", name="mode_allowed"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    wall_seconds: Mapped[Decimal] = mapped_column(Numeric(10, 3))
    git_sha: Mapped[str] = mapped_column(Text)
    git_dirty: Mapped[bool] = mapped_column(Boolean)
    split: Mapped[str] = mapped_column(Text)  # dev | test | smoke | synthetic-eval | a folder
    synthetic: Mapped[bool] = mapped_column(Boolean)
    claims_hash: Mapped[str] = mapped_column(CHAR(64))
    dataset_hashes: Mapped[dict[str, Any]] = mapped_column(JSONB)
    prompt_versions: Mapped[dict[str, Any]] = mapped_column(JSONB)
    provider: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    extractor: Mapped[str] = mapped_column(Text)
    matcher: Mapped[str] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(Text)
    n_claims: Mapped[int] = mapped_column(Integer)
    verdict_accuracy: Mapped[Decimal | None] = mapped_column(Numeric(6, 4))
    # A deliberate one-off neuron cap for a --record run (--cap-override), else NULL.
    cap_override: Mapped[int | None] = mapped_column(Integer)
    report_path: Mapped[str | None] = mapped_column(Text)


class QueryLog(Base):
    """One processed request. Stores the claim's SHA-256 only, never its text (rule 9)."""

    __tablename__ = "query_log"
    __table_args__ = (
        CheckConstraint("claim_sha256 ~ '^[0-9a-f]{64}$'", name="claim_sha256_hex"),
        CheckConstraint(
            f"verdict IS NULL OR {_in_list('verdict', VERDICTS)}", name="verdict_allowed"
        ),
        CheckConstraint("latency_ms >= 0", name="latency_non_negative"),
        CheckConstraint("tokens_in >= 0 AND tokens_out >= 0", name="tokens_non_negative"),
        CheckConstraint("cost_usd >= 0", name="cost_non_negative"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    claim_sha256: Mapped[str] = mapped_column(CHAR(64))
    # NULL when no verdict was reached (e.g. needs_clarification); see reason_code.
    verdict: Mapped[str | None] = mapped_column(Text)
    reason_code: Mapped[str] = mapped_column(Text)
    latency_ms: Mapped[int] = mapped_column(Integer)
    tokens_in: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    tokens_out: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), server_default=text("0"))
    # Indexed: the daily LLM budget check sums cost_usd by date.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class LlmCall(Base):
    """One billed LLM call (record or live mode), for the daily budget (ADR 0022).

    Holds no claim text and no hash of it: only what was spent, on which model, and why.
    Replayed calls cost nothing and are not written here.
    """

    __tablename__ = "llm_calls"
    __table_args__ = (
        CheckConstraint("tokens_in >= 0 AND tokens_out >= 0", name="tokens_non_negative"),
        CheckConstraint("cost_usd >= 0", name="cost_non_negative"),
        CheckConstraint("latency_ms >= 0", name="latency_non_negative"),
        CheckConstraint("neurons IS NULL OR neurons >= 0", name="neurons_non_negative"),
        CheckConstraint(
            "cassette_key IS NULL OR cassette_key ~ '^[0-9a-f]{64}$'", name="cassette_key_hex"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    # Indexed: the budget check sums cost_usd for the current UTC day.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    provider: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    # Why the call was made, e.g. "wiring_check", "eval", "extract".
    purpose: Mapped[str] = mapped_column(Text)
    cassette_key: Mapped[str | None] = mapped_column(CHAR(64))
    tokens_in: Mapped[int] = mapped_column(Integer)
    tokens_out: Mapped[int] = mapped_column(Integer)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    latency_ms: Mapped[int] = mapped_column(Integer)
    # Cloudflare Workers AI usage in neurons (ADR 0024); NULL for providers not metered in
    # neurons. Migration 0006.
    neurons: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))


# Read-only view (migration 0004): the highest revision per series, place and period.
# All reads of current values go through it; `observations` directly only for history.
# Kept on its own MetaData so Alembic autogenerate doesn't try to create it as a table.
VIEW_METADATA = MetaData()
latest_observations = Table(
    "latest_observations",
    VIEW_METADATA,
    *(Column(column.name, column.type) for column in Observation.__table__.columns),
)
