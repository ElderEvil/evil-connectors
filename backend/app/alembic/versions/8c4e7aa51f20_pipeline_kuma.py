"""Optional encrypted Kuma Push token and delivery status."""

import sqlalchemy as sa
from alembic import op

revision = "8c4e7aa51f20"
down_revision = "763df9b5eb6c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "pipeline", sa.Column("kuma_token_encrypted", sa.Text(), nullable=True)
    )
    op.add_column("pipeline", sa.Column("kuma_attempt", sa.Uuid(), nullable=True))
    op.add_column(
        "pipeline", sa.Column("kuma_delivery_failed", sa.Boolean(), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("pipeline", "kuma_delivery_failed")
    op.drop_column("pipeline", "kuma_attempt")
    op.drop_column("pipeline", "kuma_token_encrypted")
