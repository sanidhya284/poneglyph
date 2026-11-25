"""Read stored observations as verdict rows (P16). The I/O side of the verdict engine.

Reads current values through `latest_observations` (ADR 0021), joined to their series (for the
definition) and geography (for the place and its level). The verdict engine itself stays pure
(rule 2) and only ever sees the returned `Row` objects.
"""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from poneglyph.db.models import Geography, Series, latest_observations
from poneglyph.dimensions import ActivityMeasure, AgeGroup, BreakdownType, Indicator, Sector, Sex
from poneglyph.verdict.types import Row


def rows_for(session: Session, indicator: Indicator, period_labels: Sequence[str]) -> list[Row]:
    """Every current row for one indicator in the given periods, at every place.

    Every place is included so the engine can use All India (M6a) and rank the States/UTs
    (highest/lowest); a baseline period is passed alongside the claim's period for a change.
    """
    obs = latest_observations.c
    statement = (
        select(
            obs.geography_id,
            Geography.name,
            Geography.level,
            obs.period_start,
            obs.period_end,
            obs.period_label,
            obs.value,
            obs.source_id,
            obs.source_table,
            obs.report_page,
            Series.code,
            Series.activity_measure,
            Series.age_group,
            Series.sex,
            Series.sector,
            Series.breakdown_type,
            Series.breakdown_value,
        )
        .join(Series, Series.id == obs.series_id)
        .join(Geography, Geography.id == obs.geography_id)
        .where(Series.indicator == indicator.value, obs.period_label.in_(list(period_labels)))
    )
    rows: list[Row] = []
    for record in session.execute(statement):
        rows.append(
            Row(
                indicator=indicator,
                geography_id=record.geography_id,
                geography_name=record.name,
                geography_level=record.level,
                period_start=record.period_start,
                period_end=record.period_end,
                period_label=record.period_label,
                activity_measure=ActivityMeasure(record.activity_measure),
                age_group=AgeGroup(record.age_group),
                sex=Sex(record.sex),
                sector=Sector(record.sector),
                breakdown_type=(
                    BreakdownType(record.breakdown_type) if record.breakdown_type else None
                ),
                breakdown_value=record.breakdown_value,
                value=record.value,
                source_id=record.source_id,
                report_table=record.source_table,
                report_page=record.report_page,
                series_code=record.code,
            )
        )
    return rows
