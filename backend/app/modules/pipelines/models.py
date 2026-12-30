from datetime import datetime
from uuid import UUID

from evillab_kit import BaseUUIDModel
from evillab_kit.types import UTCDateTime
from sqlalchemy import Text
from sqlmodel import Field


class Pipeline(BaseUUIDModel, table=True):
    user_id: UUID = Field(foreign_key="user.id", ondelete="CASCADE", index=True)
    name: str = Field(max_length=80)
    source_id: UUID = Field(foreign_key="connector.id", ondelete="CASCADE")
    destination_id: UUID = Field(foreign_key="connector.id", ondelete="CASCADE")
    target: str = Field(max_length=127)
    bucket: str | None = Field(default=None, max_length=63)
    sql_encrypted: str = Field(sa_type=Text)
    interval_minutes: int | None = None
    next_run: datetime | None = Field(
        default=None, sa_type=UTCDateTime(timezone=True), index=True
    )
    last_run: datetime | None = Field(default=None, sa_type=UTCDateTime(timezone=True))
    status: str = Field(default="ready", max_length=16)
    last_rows: int | None = None
    last_output: str | None = None
    last_error: str | None = None
