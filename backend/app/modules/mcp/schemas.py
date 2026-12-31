"""MCP input bounds and explicit projections of connector and pipeline data."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.pipelines.schemas import FailureAssessment

Limit = Annotated[int, Field(ge=1, le=100)]
SqlText = Annotated[str, Field(min_length=1, max_length=100_000)]
Name = Annotated[str, Field(min_length=1, max_length=128)]


class Connection(BaseModel):
    id: UUID
    name: str
    driver: str


class Column(BaseModel):
    name: str
    data_type: str
    nullable: bool
    is_primary_key: bool


class Pipeline(BaseModel):
    id: UUID
    name: str
    source_id: UUID
    destination_id: UUID
    status: str
    last_run: datetime | None
    last_rows: int | None
    next_run: datetime | None


class Attempt(BaseModel):
    id: UUID
    started_at: datetime
    status: str
    phase: str
    trigger: str
    duration_ms: int | None
    rows: int | None
    assessment: FailureAssessment | None = None
    jev_available: bool = False


class Destination(BaseModel):
    status: str
    missing_columns: list[str]
