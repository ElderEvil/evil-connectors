"""Store Kafka pipeline definitions and partition checkpoints."""

import sqlalchemy as sa
from alembic import op

revision = "b7d3af142d91"
down_revision = "7df4d29826a1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pipeline", sa.Column("stream", sa.JSON()))
    op.add_column(
        "pipeline",
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
    )
    for table in ("pipeline", "pipelinerun"):
        op.add_column(table, sa.Column("next_offset", sa.String(20)))


def downgrade() -> None:
    # A pre-stream worker cannot safely execute these definitions.
    if (
        op.get_bind()
        .execute(sa.text("SELECT 1 FROM pipeline WHERE stream IS NOT NULL LIMIT 1"))
        .first()
    ):
        raise RuntimeError("Remove Kafka pipelines before downgrading")
    for table in ("pipeline", "pipelinerun"):
        op.drop_column(table, "next_offset")
    op.drop_column("pipeline", "retry_count")
    op.drop_column("pipeline", "stream")
