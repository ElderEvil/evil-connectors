"""add_pipelines

Revision ID: 2eb98d87c922
Revises: 86e108be3d89
Create Date: 2026-12-30 17:46:22.385777

"""

from alembic import op
import sqlalchemy as sa
import evillab_kit.types
import sqlmodel.sql.sqltypes


# revision identifiers, used by Alembic.
revision = "2eb98d87c922"
down_revision = "86e108be3d89"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "pipeline",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sqlmodel.sql.sqltypes.AutoString(length=80), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("destination_id", sa.Uuid(), nullable=False),
        sa.Column(
            "target", sqlmodel.sql.sqltypes.AutoString(length=127), nullable=False
        ),
        sa.Column("bucket", sqlmodel.sql.sqltypes.AutoString(length=63), nullable=True),
        sa.Column("sql_encrypted", sa.Text(), nullable=False),
        sa.Column("interval_minutes", sa.Integer(), nullable=True),
        sa.Column(
            "next_run", evillab_kit.types.UTCDateTime(timezone=True), nullable=True
        ),
        sa.Column(
            "last_run", evillab_kit.types.UTCDateTime(timezone=True), nullable=True
        ),
        sa.Column(
            "status", sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False
        ),
        sa.Column("last_rows", sa.Integer(), nullable=True),
        sa.Column("last_output", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
        sa.Column("last_error", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
        sa.ForeignKeyConstraint(
            ["destination_id"], ["connector.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["source_id"], ["connector.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_pipeline_id"), "pipeline", ["id"], unique=False)
    op.create_index(
        op.f("ix_pipeline_next_run"), "pipeline", ["next_run"], unique=False
    )
    op.create_index(op.f("ix_pipeline_user_id"), "pipeline", ["user_id"], unique=False)


def downgrade():
    op.drop_index(op.f("ix_pipeline_user_id"), table_name="pipeline")
    op.drop_index(op.f("ix_pipeline_next_run"), table_name="pipeline")
    op.drop_index(op.f("ix_pipeline_id"), table_name="pipeline")
    op.drop_table("pipeline")
