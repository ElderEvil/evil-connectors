from datetime import datetime
from uuid import UUID

from evillab_kit import BaseUUIDModel, utcnow
from evillab_kit.types import UTCDateTime
from sqlalchemy import BigInteger
from sqlmodel import Field


class AuditEvent(BaseUUIDModel, table=True):
    """Historical identifiers must survive key revocation and account deletion."""

    occurred_at: datetime = Field(
        default_factory=utcnow, sa_type=UTCDateTime(timezone=True), index=True
    )
    connector_id: UUID = Field(index=True)
    actor_id: UUID
    action: str = Field(max_length=32)
    request_id: UUID | None = None
    key_id: UUID | None = Field(default=None, index=True)
    grantee_id: UUID | None = None
    can_write: bool | None = None
    previous_write: bool | None = None
    expires_at: datetime | None = Field(
        default=None, sa_type=UTCDateTime(timezone=True)
    )
    success: bool | None = None
    rows: int | None = Field(default=None, sa_type=BigInteger)
