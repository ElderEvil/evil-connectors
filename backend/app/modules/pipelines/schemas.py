from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.events.schemas import Partition
from app.modules.storage.schemas import Bucket

ColumnName = Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")]


class StreamSource(Partition):
    start: Literal["earliest", "latest"] = "earliest"
    batch_size: int = Field(default=100, ge=1, le=500)


class Definition(BaseModel):
    stream: StreamSource | None = None
    watermark_column: ColumnName | None = None
    upsert_key: ColumnName | None = None
    name: str = Field(max_length=80, pattern=r"\S")
    source_id: UUID
    destination_id: UUID
    target: str = Field(min_length=1, max_length=127)
    bucket: Bucket | None = None
    interval_minutes: int | None = Field(default=None, ge=5, le=43200)


class PipelineCreate(Definition):
    sql: str | None = Field(
        default=None, min_length=1, max_length=100000, pattern=r"\S"
    )


class PipelinePublic(Definition):
    retry_count: int = 0
    next_offset: str | None = None
    watermark: str | None = None
    id: UUID
    next_run: datetime | None
    last_run: datetime | None
    last_rows: int | None
    last_error: str | None
    last_output: str | None
    status: str


class RunPublic(BaseModel):
    next_offset: str | None = None
    watermark: str | None = None
    id: UUID
    started_at: datetime
    trigger: str
    status: str
    phase: str
    duration_ms: int | None
    rows: int | None
    output: str | None
    error: str | None


class PipelineOverview(BaseModel):
    online: bool
    heartbeat: datetime | None
    running: int
    failed: int
    scheduled: int
