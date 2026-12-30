from datetime import datetime
from uuid import UUID

from evillab_kit import BaseUUIDModel
from evillab_kit.types import UTCDateTime
from sqlmodel import Field


class ActiveQuery(BaseUUIDModel, table=True):
    user_id: UUID = Field(foreign_key="user.id", ondelete="CASCADE", index=True)
    connector_id: UUID = Field(foreign_key="connector.id", ondelete="CASCADE")
    started_at: datetime = Field(sa_type=UTCDateTime(timezone=True))
    write: bool
