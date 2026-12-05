"""prompt injection monitoring counts

query_logs.flagged_evidence_count: evidence passages with instruction-like text per answer (app/generation/guard.py).
query_logs.removed_link_count: images / URLs removed from an answer because the evidence did not contain them.
Both feed /admin/stats (note 10). NOT NULL with a constant default: catalog-only change in Postgres 11+, no rewrite.

Revision ID: 44edab72b69a
Revises: 4ccb787028e1
Create Date: 2026-12-05 21:17:54.491057

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "44edab72b69a"
down_revision: str | Sequence[str] | None = "4ccb787028e1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("query_logs", sa.Column("flagged_evidence_count", sa.Integer(), server_default="0", nullable=False))
    op.add_column("query_logs", sa.Column("removed_link_count", sa.Integer(), server_default="0", nullable=False))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("query_logs", "removed_link_count")
    op.drop_column("query_logs", "flagged_evidence_count")
