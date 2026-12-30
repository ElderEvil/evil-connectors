from datetime import datetime
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, Field


def valid_key(key: str) -> str:
    if len(key.encode()) > 1024 or any(p in (".", "..") for p in key.split("/")):
        raise ValueError("Invalid object key")
    return key


Key = Annotated[str, Field(min_length=1, max_length=1024), AfterValidator(valid_key)]
ETag = Annotated[str, Field(pattern=r'^"[!#-~]+"$', max_length=256)]
Bucket = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")]


class ObjectInfo(BaseModel):
    key: str
    size: int
    modified: datetime
    etag: str


class ObjectDetails(ObjectInfo):
    content_type: str
    metadata: dict[str, str]


class ObjectPage(BaseModel):
    objects: list[ObjectInfo]
    folders: list[str]
    next_token: str | None


class RenameRequest(BaseModel):
    key: Key
    destination: Key
    etag: ETag


class Preview(BaseModel):
    columns: list[str]
    rows: list[list[Any]]
    truncated: bool
