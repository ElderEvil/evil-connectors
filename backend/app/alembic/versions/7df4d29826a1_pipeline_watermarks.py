"""Add optional incremental reads and keyed writes to pipelines."""

import sqlalchemy as sa
from alembic import op

revision = "7df4d29826a1"
down_revision = "83c79b8dc3bd"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pipeline", sa.Column("watermark_column", sa.String(63)))
    op.add_column("pipeline", sa.Column("upsert_key", sa.String(63)))
    for table in ("pipeline", "pipelinerun"):
        op.add_column(table, sa.Column("watermark", sa.String(20)))


def downgrade() -> None:
    for table in ("pipeline", "pipelinerun"):
        op.drop_column(table, "watermark")
    op.drop_column("pipeline", "upsert_key")
    op.drop_column("pipeline", "watermark_column")
