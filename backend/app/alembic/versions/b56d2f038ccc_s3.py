"""S3-compatible storage settings."""

import sqlalchemy as sa
from alembic import op

revision = "b56d2f038ccc"
down_revision = "a75cfd35b187"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("connector", sa.Column("endpoint", sa.String(512)))
    op.add_column("connector", sa.Column("region", sa.String(64)))
    op.add_column("connector", sa.Column("access_key_id", sa.String(128)))


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT 1 FROM connector WHERE driver='s3' LIMIT 1")):
        raise RuntimeError("Archive and remove S3 connectors before downgrading")
    for field in ("access_key_id", "region", "endpoint"):
        op.drop_column("connector", field)
