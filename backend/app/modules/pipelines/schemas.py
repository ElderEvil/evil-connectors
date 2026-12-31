from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, SecretStr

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
    kuma_url: SecretStr | None = None
    sql: str | None = Field(
        default=None, min_length=1, max_length=100000, pattern=r"\S"
    )


class KumaTest(BaseModel):
    pipeline_id: UUID | None = None
    name: str | None = Field(default=None, max_length=80)
    kuma_url: SecretStr | None = None


class KumaResult(BaseModel):
    accepted: bool


class PipelinePublic(Definition):
    kuma_enabled: bool = False
    kuma_failed: bool = False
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


ReviewArea = Literal["access", "source", "destination", "recurring", "review"]


FailurePhase = Literal["access", "source", "destination", "unknown"]


class DestinationCheck(BaseModel):
    status: Literal[
        "missing", "not_visible", "unavailable", "missing_columns", "present", "matched"
    ]
    missing_columns: list[str] = Field(default_factory=list)
    draft: str | None = None


class FailureEvidence(BaseModel):
    """Closed allowlist. Do not add identifiers, SQL or free-form fields."""

    phase: FailurePhase
    trigger: Literal["scheduled", "manual", "retry", "unknown"]
    duration: Literal["under_1s", "1_to_15s", "over_15s", "unknown"]
    destination_visible: bool | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    column_names_match: bool | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    earlier_attempts: int = Field(ge=0, le=5)
    earlier_failures: int = Field(ge=0, le=5)
    same_phase_failures: int = Field(ge=0, le=5)


class FailureAssessment(BaseModel):
    evidence: FailureEvidence
    choice: ReviewArea
    confidence: float
    review_required: bool
    assessed_at: datetime
    model: str
    policy: str


class RunPublic(BaseModel):
    jev_available: bool = False
    assessment: FailureAssessment | None = None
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
    kuma_available: bool = False
    online: bool
    heartbeat: datetime | None
    running: int
    failed: int
    scheduled: int


MetricWindow = Literal["1h", "24h", "7d"]


class RunBucket(BaseModel):
    started_at: datetime
    succeeded: int = 0
    failed: int = 0
    rows: int = 0
    duration_ms: int = 0
    timed_runs: int = 0


class PipelineMetrics(BaseModel):
    interval_minutes: int
    buckets: list[RunBucket]


class PartitionLag(BaseModel):
    observed_at: datetime
    earliest: str
    end: str
    next_offset: str | None
    lag: str | None
    state: Literal["ready", "uninitialized", "expired"]
