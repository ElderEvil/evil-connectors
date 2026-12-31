"""Add scoped personal tokens

Revision ID: 763df9b5eb6c
Revises: c52791bd410f
Create Date: 2026-12-31 12:15:00.489368

"""

import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op

# revision identifiers, used by Alembic.
revision = "763df9b5eb6c"
down_revision = "c52791bd410f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "personaltoken",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sqlmodel.sql.sqltypes.AutoString(length=80), nullable=False),
        sa.Column(
            "digest", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("catalog", sa.Boolean(), nullable=False),
        sa.Column("query", sa.Boolean(), nullable=False),
        sa.Column("pipelines", sa.Boolean(), nullable=False),
        sa.Column("assess", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("digest"),
    )
    op.create_index(op.f("ix_personaltoken_id"), "personaltoken", ["id"], unique=False)
    op.create_index(
        op.f("ix_personaltoken_user_id"), "personaltoken", ["user_id"], unique=False
    )
    op.create_table(
        "tokenconnection",
        sa.Column("token_id", sa.Uuid(), nullable=False),
        sa.Column("connector_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["connector_id"], ["connector.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["token_id"], ["personaltoken.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("token_id", "connector_id"),
    )


def downgrade() -> None:
    op.drop_table("tokenconnection")
    op.drop_index(op.f("ix_personaltoken_user_id"), table_name="personaltoken")
    op.drop_index(op.f("ix_personaltoken_id"), table_name="personaltoken")
    op.drop_table("personaltoken")
