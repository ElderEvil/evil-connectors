"""Record connector access changes and execution metadata independently of query history."""
import sqlalchemy as sa
from alembic import op

revision="a69c21df4580"
down_revision="b7d3af142d91"
branch_labels=None
depends_on=None

def upgrade()->None:
    op.create_table("auditevent",
        sa.Column("id",sa.Uuid(),primary_key=True),
        sa.Column("occurred_at",sa.DateTime(timezone=True),nullable=False),
        sa.Column("actor_id",sa.Uuid(),nullable=False),
        sa.Column("connector_id",sa.Uuid(),nullable=False),
        sa.Column("action",sa.String(32),nullable=False),
        sa.Column("request_id",sa.Uuid()),
        sa.Column("key_id",sa.Uuid()),
        sa.Column("grantee_id",sa.Uuid()),
        sa.Column("can_write",sa.Boolean()),
        sa.Column("previous_write",sa.Boolean()),
        sa.Column("expires_at",sa.DateTime(timezone=True)),
        sa.Column("success",sa.Boolean()),
        sa.Column("rows",sa.BigInteger()),
    )
    for name in ("connector_id","occurred_at","key_id"):
        op.create_index(f"ix_auditevent_{name}","auditevent",[name])

def downgrade()->None:
    op.drop_table("auditevent")
