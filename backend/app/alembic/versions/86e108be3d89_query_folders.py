"""query_folders

Revision ID: 86e108be3d89
Revises: 69c43ee3c2dd
Create Date: 2026-12-30 17:42:09.065691

"""

from alembic import op
import sqlalchemy as sa
import sqlmodel.sql.sqltypes


# revision identifiers, used by Alembic.
revision = "86e108be3d89"
down_revision = "69c43ee3c2dd"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "savedquery",
        sa.Column("folder", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=True),
    )


def downgrade():
    op.drop_column("savedquery", "folder")
