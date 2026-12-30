from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class GrantRequest(BaseModel):
    email: EmailStr
    can_write: bool = False


class GrantPublic(GrantRequest):
    user_id: UUID


class KeyRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)
    can_write: bool = False
    days: int = Field(default=30, ge=1, le=365)


class KeyPublic(BaseModel):
    id: UUID
    name: str
    can_write: bool
    expires_at: datetime


class IssuedKey(KeyPublic):
    token: str


class AccessList(BaseModel):
    grants: list[GrantPublic]
    keys: list[KeyPublic]
