"""llm_calls.neurons for Cloudflare Workers AI (additive)

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-24 18:00:00.000000

Adds a nullable `neurons` column (ADR 0024): Workers AI meters usage in neurons, and the daily
budget guard sums them per provider. Existing rows (Ollama) stay NULL.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "llm_calls", sa.Column("neurons", sa.Numeric(precision=12, scale=3), nullable=True)
    )
    op.create_check_constraint(
        op.f("ck_llm_calls_neurons_non_negative"),
        "llm_calls",
        "neurons IS NULL OR neurons >= 0",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("ck_llm_calls_neurons_non_negative"), "llm_calls", type_="check")
    op.drop_column("llm_calls", "neurons")
