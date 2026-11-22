"""latest_observations view

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-23 00:12:32.905469

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# The highest revision per series, place and period (ADR 0010, ADR 0021).
# Observations are append-only, so a revision is a new row; this view hides older revisions.
CREATE_VIEW = """
CREATE VIEW latest_observations AS
SELECT DISTINCT ON (series_id, geography_id, period_start, period_end) *
FROM observations
ORDER BY series_id, geography_id, period_start, period_end, revision DESC
"""


def upgrade() -> None:
    """Upgrade schema."""
    op.execute(CREATE_VIEW)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP VIEW IF EXISTS latest_observations")
