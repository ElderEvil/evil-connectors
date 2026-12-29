"""Add updated_at to User and Item

Revision ID: 4f9e2c1a7b3d
Revises: fe56fa70289e
Create Date: 2026-12-30 00:30:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '4f9e2c1a7b3d'
down_revision = 'fe56fa70289e'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('item', sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('user', sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column('user', 'updated_at')
    op.drop_column('item', 'updated_at')
