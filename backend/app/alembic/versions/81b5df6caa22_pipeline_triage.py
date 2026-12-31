"""Keep the metadata and decision for a failed pipeline attempt."""
import sqlalchemy as sa
from alembic import op

revision="81b5df6caa22"
down_revision="a69c21df4580"
branch_labels=None
depends_on=None

def upgrade()->None:
    op.add_column("pipelinerun",sa.Column("assessment",sa.JSON()))
    op.add_column("pipelinerun",sa.Column("triage_requested_at",sa.DateTime(timezone=True)))

def downgrade()->None:
    op.drop_column("pipelinerun","triage_requested_at")
    op.drop_column("pipelinerun","assessment")
