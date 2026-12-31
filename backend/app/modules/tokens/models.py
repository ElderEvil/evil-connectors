from datetime import datetime
from uuid import UUID

from evillab_kit import BaseUUIDModel
from evillab_kit.types import UTCDateTime
from sqlmodel import Field, SQLModel


class PersonalToken(BaseUUIDModel, table=True):
    user_id: UUID = Field(foreign_key="user.id", ondelete="CASCADE", index=True)
    name: str = Field(max_length=80)
    digest: str = Field(unique=True, max_length=64)
    expires_at: datetime = Field(sa_type=UTCDateTime(timezone=True))
    catalog: bool
    query: bool
    pipelines: bool
    assess: bool


class TokenConnection(SQLModel, table=True):
    token_id: UUID = Field(
        foreign_key="personaltoken.id", ondelete="CASCADE", primary_key=True
    )
    connector_id: UUID = Field(
        foreign_key="connector.id", ondelete="CASCADE", primary_key=True
    )
