"""dashboard_activity

Revision ID: 69c43ee3c2dd
Revises: b56d2f038ccc
Create Date: 2026-12-30 17:22:23.911087

"""

from alembic import op
import evillab_kit.types
import sqlalchemy as sa
import sqlmodel.sql.sqltypes


# revision identifiers, used by Alembic.
revision = "69c43ee3c2dd"
down_revision = "b56d2f038ccc"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "connectionusage",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("connector_id", sa.Uuid(), nullable=False),
        sa.Column("pinned", sa.Boolean(), nullable=False),
        sa.Column(
            "last_used", evillab_kit.types.UTCDateTime(timezone=True), nullable=True
        ),
        sa.Column("bucket_count", sa.Integer(), nullable=True),
        sa.Column(
            "listed_at", evillab_kit.types.UTCDateTime(timezone=True), nullable=True
        ),
        sa.ForeignKeyConstraint(["connector_id"], ["connector.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "connector_id"),
    )
    op.create_table(
        "queryrun",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("connector_id", sa.Uuid(), nullable=False),
        sa.Column(
            "ran_at", evillab_kit.types.UTCDateTime(timezone=True), nullable=False
        ),
        sa.Column(
            "snippet_encrypted", sqlmodel.sql.sqltypes.AutoString(), nullable=True
        ),
        sa.Column("write", sa.Boolean(), nullable=False),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("rows", sa.Integer(), nullable=True),
        sa.Column("duration_ms", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(["connector_id"], ["connector.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_queryrun_connector_id"), "queryrun", ["connector_id"], unique=False
    )
    op.create_index(op.f("ix_queryrun_id"), "queryrun", ["id"], unique=False)
    op.create_index(
        "ix_queryrun_user_time", "queryrun", ["user_id", "ran_at"], unique=False
    )
    op.create_table(
        "savedquery",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("connector_id", sa.Uuid(), nullable=False),
        sa.Column("name", sqlmodel.sql.sqltypes.AutoString(length=80), nullable=False),
        sa.Column("sql_encrypted", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["connector_id"], ["connector.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_savedquery_connector_id"), "savedquery", ["connector_id"], unique=False
    )
    op.create_index(op.f("ix_savedquery_id"), "savedquery", ["id"], unique=False)
    op.create_index(
        op.f("ix_savedquery_user_id"), "savedquery", ["user_id"], unique=False
    )


def downgrade():
    op.drop_index(op.f("ix_savedquery_user_id"), table_name="savedquery")
    op.drop_index(op.f("ix_savedquery_id"), table_name="savedquery")
    op.drop_index(op.f("ix_savedquery_connector_id"), table_name="savedquery")
    op.drop_table("savedquery")
    op.drop_index("ix_queryrun_user_time", table_name="queryrun")
    op.drop_index(op.f("ix_queryrun_id"), table_name="queryrun")
    op.drop_index(op.f("ix_queryrun_connector_id"), table_name="queryrun")
    op.drop_table("queryrun")
    op.drop_table("connectionusage")
