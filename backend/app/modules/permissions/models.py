from datetime import datetime
from uuid import UUID

from evillab_kit import BaseUUIDModel
from evillab_kit.types import UTCDateTime
from sqlmodel import Field, SQLModel


class ConnectorGrant(SQLModel, table=True):
    connector_id: UUID = Field(
        foreign_key="connector.id", ondelete="CASCADE", primary_key=True
    )
    user_id: UUID = Field(
        foreign_key="user.id", ondelete="CASCADE", primary_key=True, index=True
    )
    can_write: bool = False


class ConnectorKey(BaseUUIDModel, table=True):
    connector_id: UUID = Field(
        foreign_key="connector.id", ondelete="CASCADE", index=True
    )
    name: str = Field(max_length=80)
    digest: str = Field(unique=True, max_length=64)
    can_write: bool = False
    expires_at: datetime = Field(sa_type=UTCDateTime(timezone=True))
