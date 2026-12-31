"""Allow encrypted Kubernetes service account tokens."""

import sqlalchemy as sa
from alembic import op

revision = "c52791bd410f"
down_revision = "81b5df6caa22"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("connector", "password_encrypted", type_=sa.String(8192))


def downgrade() -> None:
    # PostgreSQL rejects narrowing when a stored token would be truncated.
    op.alter_column("connector", "password_encrypted", type_=sa.String(2048))
