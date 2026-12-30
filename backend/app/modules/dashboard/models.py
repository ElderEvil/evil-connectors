from datetime import datetime
from uuid import UUID

from evillab_kit import BaseUUIDModel
from evillab_kit.types import UTCDateTime
from sqlalchemy import Index, Text
from sqlmodel import Field, SQLModel


class ConnectionUsage(SQLModel, table=True):
    user_id: UUID = Field(foreign_key="user.id", ondelete="CASCADE", primary_key=True)
    connector_id: UUID = Field(
        foreign_key="connector.id", ondelete="CASCADE", primary_key=True
    )
    pinned: bool = False
    last_used: datetime | None = Field(default=None, sa_type=UTCDateTime(timezone=True))
    bucket_count: int | None = None
    listed_at: datetime | None = Field(default=None, sa_type=UTCDateTime(timezone=True))


class QueryRun(BaseUUIDModel, table=True):
    __table_args__ = (Index("ix_queryrun_user_time", "user_id", "ran_at"),)
    user_id: UUID = Field(foreign_key="user.id", ondelete="CASCADE")
    connector_id: UUID = Field(
        foreign_key="connector.id", ondelete="CASCADE", index=True
    )
    ran_at: datetime = Field(sa_type=UTCDateTime(timezone=True))
    snippet_encrypted: str | None
    write: bool
    success: bool
    rows: int | None
    duration_ms: float


class SavedQuery(BaseUUIDModel, table=True):
    user_id: UUID = Field(foreign_key="user.id", ondelete="CASCADE", index=True)
    connector_id: UUID = Field(
        foreign_key="connector.id", ondelete="CASCADE", index=True
    )
    name: str = Field(max_length=80)
    folder: str | None = Field(default=None, max_length=64)
    sql_encrypted: str = Field(sa_type=Text)
