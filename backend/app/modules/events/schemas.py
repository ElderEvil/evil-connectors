from pydantic import BaseModel, Field


class Topic(BaseModel):
    name: str
    partitions: list[int]


class Partition(BaseModel):
    topic: str = Field(pattern=r"^[A-Za-z0-9._-]{1,249}$")
    partition: int = Field(ge=0, le=2**31 - 1)


class Browse(Partition):
    # Decimal strings keep 64-bit Kafka offsets exact in JavaScript.
    start: str = Field(default="latest", pattern=r"^(latest|earliest|[0-9]{1,19})$")
    limit: int = Field(default=20, ge=1, le=50)


class Event(BaseModel):
    offset: str
    timestamp_ms: int | None
    key: str | None
    headers: list[tuple[str, str | None]]
    value: str | None
    truncated: bool


class Messages(BaseModel):
    earliest: str
    end: str
    messages: list[Event]
    next_offset: str | None = None


class GroupPartition(Partition):
    group: str = Field(min_length=1, max_length=255, pattern=r"^[^\x00]+$")


class Lag(BaseModel):
    committed: str | None
    end: str
    lag: str | None


class Follow(Partition):
    offset: str | None = Field(default=None, pattern=r"^[0-9]{1,19}$")


class Batch(BaseModel):
    next_offset: str
    messages: list[Event]
