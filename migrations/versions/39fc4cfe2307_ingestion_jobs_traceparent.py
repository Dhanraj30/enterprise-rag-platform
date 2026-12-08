"""ingestion_jobs.traceparent: the W3C trace context of the request that queued the job (note 12).

The worker links its `ingest.job` span to it, so an upload and the indexing it caused can be found from each other.
Nullable: NULL when tracing is off, and for every job queued before this migration.

Revision ID: 39fc4cfe2307
Revises: a4e120400221
Create Date: 2026-12-09 00:15:17.125536
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "39fc4cfe2307"
down_revision: str | Sequence[str] | None = "a4e120400221"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("ingestion_jobs", sa.Column("traceparent", sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column("ingestion_jobs", "traceparent")
