"""Find geographies by name through their aliases (normalised with match/normalise.py)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from poneglyph.db.models import Geography, GeographyAlias
from poneglyph.match.normalise import normalise_name


def find_geographies(session: Session, name: str) -> list[Geography]:
    """All geographies whose alias equals the normalised name (0 or 1 by the unique alias)."""
    statement = (
        select(Geography)
        .join(GeographyAlias, GeographyAlias.geography_id == Geography.id)
        .where(GeographyAlias.alias == normalise_name(name))
    )
    return list(session.scalars(statement))
