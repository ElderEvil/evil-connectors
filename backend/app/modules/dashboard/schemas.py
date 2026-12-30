from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.connectors.models import ConnectorDriver


class ConnectionSummary(BaseModel):
    id: UUID
    name: str
    driver: ConnectorDriver
    last_used: datetime | None
    pinned: bool
    shared: bool
    bucket_count: int | None


class ActivityDay(BaseModel):
    day: date
    succeeded: int = 0
    failed: int = 0


class RunSummary(BaseModel):
    id: UUID
    connector_id: UUID
    ran_at: datetime
    snippet: str | None
    write: bool
    success: bool
    rows: int | None
    duration_ms: float


class SaveRequest(BaseModel):
    folder: str | None = Field(default=None, max_length=64)
    name: str = Field(min_length=1, max_length=80, pattern=r"\S")
    sql: str = Field(min_length=1, max_length=100000, pattern=r"\S")


class Bookmark(BaseModel):
    folder: str | None = None
    id: UUID
    connector_id: UUID
    name: str


class Dashboard(BaseModel):
    connections: list[ConnectionSummary]
    activity: list[ActivityDay]
    runs: list[RunSummary]
    saved: list[Bookmark]
    assistant_enabled: bool
