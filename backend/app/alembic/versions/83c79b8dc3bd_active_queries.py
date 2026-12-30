"""active_queries

Revision ID: 83c79b8dc3bd
Revises: 3c16fff7cd4f
Create Date: 2026-12-30 18:24:34.260891

"""
from alembic import op
import sqlalchemy as sa
import evillab_kit.types
import sqlmodel.sql.sqltypes


# revision identifiers, used by Alembic.
revision = '83c79b8dc3bd'
down_revision = '3c16fff7cd4f'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('activequery',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('connector_id', sa.Uuid(), nullable=False),
    sa.Column('started_at', evillab_kit.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('write', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['connector_id'], ['connector.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_activequery_id'), 'activequery', ['id'], unique=False)
    op.create_index(op.f('ix_activequery_user_id'), 'activequery', ['user_id'], unique=False)


def downgrade():
    op.drop_index(op.f('ix_activequery_user_id'), table_name='activequery')
    op.drop_index(op.f('ix_activequery_id'), table_name='activequery')
    op.drop_table('activequery')
