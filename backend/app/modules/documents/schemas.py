from pydantic import BaseModel, Field


class FindDocuments(BaseModel):
    collection: str = Field(min_length=1, max_length=255)
    filter_json: str = Field(default="{}", max_length=4096)
    offset: int = Field(default=0, ge=0, le=1_000_000)
    limit: int = Field(default=20, ge=1, le=50)


class DocumentPreview(BaseModel):
    content: str
    truncated: bool


class DocumentPage(BaseModel):
    documents: list[DocumentPreview]
    has_more: bool
