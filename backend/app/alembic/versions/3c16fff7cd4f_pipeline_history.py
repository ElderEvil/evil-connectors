"""pipeline_history

Revision ID: 3c16fff7cd4f
Revises: 2eb98d87c922
Create Date: 2026-12-30 18:22:01.967543

"""
from alembic import op
import sqlalchemy as sa
import evillab_kit.types
import sqlmodel.sql.sqltypes


# revision identifiers, used by Alembic.
revision = '3c16fff7cd4f'
down_revision = '2eb98d87c922'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('workerheartbeat',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('seen_at', evillab_kit.types.UTCDateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('pipelinerun',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('pipeline_id', sa.Uuid(), nullable=False),
    sa.Column('started_at', evillab_kit.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('trigger', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('status', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('phase', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('duration_ms', sa.Integer(), nullable=True),
    sa.Column('rows', sa.Integer(), nullable=True),
    sa.Column('output', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('error', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.ForeignKeyConstraint(['pipeline_id'], ['pipeline.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_pipelinerun_id'), 'pipelinerun', ['id'], unique=False)
    op.create_index(op.f('ix_pipelinerun_pipeline_id'), 'pipelinerun', ['pipeline_id'], unique=False)


def downgrade():
    op.drop_index(op.f('ix_pipelinerun_pipeline_id'), table_name='pipelinerun')
    op.drop_index(op.f('ix_pipelinerun_id'), table_name='pipelinerun')
    op.drop_table('pipelinerun')
    op.drop_table('workerheartbeat')
