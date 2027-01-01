from datetime import datetime
from uuid import UUID

from evillab_kit import BaseUUIDModel
from evillab_kit.types import UTCDateTime
from sqlalchemy import JSON, Text
from sqlmodel import Field, SQLModel

from app.core.config import settings


class Pipeline(BaseUUIDModel, table=True):
    user_id: UUID = Field(foreign_key="user.id", ondelete="CASCADE", index=True)
    name: str = Field(max_length=80)
    source_id: UUID = Field(foreign_key="connector.id", ondelete="CASCADE")
    destination_id: UUID = Field(foreign_key="connector.id", ondelete="CASCADE")
    target: str = Field(max_length=127)
    bucket: str | None = Field(default=None, max_length=63)
    stream: dict | None = Field(default=None, sa_type=JSON(none_as_null=True))
    retry_count: int = 0
    sql_encrypted: str = Field(sa_type=Text)
    watermark_column: str | None = Field(default=None, max_length=63)
    upsert_key: str | None = Field(default=None, max_length=63)
    # Keep signed 64-bit values exact when round-tripping through JavaScript.
    next_offset: str | None = Field(default=None, max_length=20)
    watermark: str | None = Field(default=None, max_length=20)
    interval_minutes: int | None = None
    next_run: datetime | None = Field(
        default=None, sa_type=UTCDateTime(timezone=True), index=True
    )
    last_run: datetime | None = Field(default=None, sa_type=UTCDateTime(timezone=True))
    status: str = Field(default="ready", max_length=16)
    last_rows: int | None = None
    last_output: str | None = None
    last_error: str | None = None
    kuma_token_encrypted: str | None = Field(
        default=None, sa_type=Text, repr=False, exclude=True
    )
    kuma_attempt: UUID | None = None
    kuma_delivery_failed: bool | None = None

    @property
    def kuma_enabled(self) -> bool:
        return bool(settings.UPTIME_KUMA_URL and self.kuma_token_encrypted)

    @property
    def kuma_failed(self) -> bool:
        return self.kuma_enabled and self.kuma_delivery_failed is True


class PipelineRun(BaseUUIDModel, table=True):
    pipeline_id: UUID = Field(foreign_key="pipeline.id", ondelete="CASCADE", index=True)
    started_at: datetime = Field(sa_type=UTCDateTime(timezone=True))
    trigger: str
    next_offset: str | None = Field(default=None, max_length=20)
    watermark: str | None = Field(default=None, max_length=20)
    status: str = "running"
    phase: str = "checking access"
    duration_ms: int | None = None
    rows: int | None = None
    output: str | None = None
    error: str | None = None
    assessment: dict | None = Field(default=None, sa_type=JSON(none_as_null=True))
    triage_requested_at: datetime | None = Field(
        default=None, sa_type=UTCDateTime(timezone=True)
    )


class WorkerHeartbeat(SQLModel, table=True):
    id: int = Field(primary_key=True)
    seen_at: datetime = Field(sa_type=UTCDateTime(timezone=True))
