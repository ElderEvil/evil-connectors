"""Fixed Linux health contracts for a collector and the consuming application."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class Measurements(BaseModel, extra="forbid", strict=True, allow_inf_nan=False):
    memory: float | None = Field(ge=0, le=100)
    swap: float | None = Field(ge=0, le=100)
    load: float | None = Field(ge=0)
    cpus: int | None = Field(gt=0, le=2**31 - 1)
    disk: int | None = Field(ge=0, le=100)
    inodes: int | None = Field(ge=0, le=100)
    sync: Literal["yes", "no"] | None


class HealthSnapshot(Measurements):
    captured_at: int = Field(ge=0, le=2**63 - 1)


class LinuxHealth(Measurements):
    version: Literal["linux_health/1"] = "linux_health/1"
    connection_id: UUID
