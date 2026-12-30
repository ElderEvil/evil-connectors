from pydantic import BaseModel, Field


class KeyRef(BaseModel):
    # Opaque transport for arbitrary binary names, including the empty key.
    key: str = Field(max_length=8192, pattern=r"^[A-Za-z0-9_-]*={0,2}$")


class Expiry(KeyRef):
    seconds: int | None = Field(ge=1, le=2147483647, strict=True)


class KeyInfo(KeyRef):
    name: str
    kind: str
    ttl_ms: int | None
    binary: bool = False


class KeyPage(BaseModel):
    keys: list[KeyInfo]
    cursor: str | None


class KeyPreview(KeyInfo):
    columns: list[str]
    rows: list[list[str]]
    truncated: bool
