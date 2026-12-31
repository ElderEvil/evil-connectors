from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Capabilities(BaseModel):
    catalog: bool = True
    query: bool = False
    pipelines: bool = False
    assess: bool = False


class TokenCreate(Capabilities):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    days: int = Field(default=30, ge=1, le=365)
    connector_ids: set[UUID] = Field(min_length=1, max_length=32)

    @model_validator(mode="after")
    def validate_scopes(self) -> Self:
        if not (self.catalog or self.query or self.pipelines):
            raise ValueError("Select at least one capability")
        if self.assess and not self.pipelines:
            raise ValueError("Jev requires pipeline inspection")
        return self


class TokenPublic(Capabilities):
    id: UUID
    name: str
    connector_ids: list[UUID]
    expires_at: datetime


class IssuedToken(TokenPublic):
    token: str
