"""Prepare a limited schema description without exposing the connector object."""

from uuid import UUID

from evillab_kit import AccessDenied, InvalidInput, NotFound
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import settings
from app.modules.connectors.service import ConnectorService


class SchemaQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_name: str = Field(min_length=1, max_length=256)
    table: str = Field(min_length=1, max_length=256)
    question: str = Field(min_length=1, max_length=2000, pattern=r"\S")


class SchemaAnswer(BaseModel):
    answer: str = Field(min_length=1, max_length=4000)
    sql: str | None = Field(default=None, max_length=10000)


class ColumnInfo(BaseModel):
    name: str
    data_type: str
    nullable: bool
    is_primary_key: bool


class SchemaPrompt(BaseModel):
    question: str
    dialect: str
    schema_name: str
    table: str
    columns: list[ColumnInfo]


def prepare_prompt(
    connectors: ConnectorService, connector_id: UUID, request: SchemaQuestion
) -> SchemaPrompt:
    if not settings.AI_ENABLED:
        raise NotFound("Schema assistant is disabled")
    if connectors.principal.key_connector_id is not None:
        raise AccessDenied("Sign in to use the schema assistant")
    connector = connectors.read_connector(connector_id)
    catalog = connectors.read_catalog_columns(
        connector_id, request.schema_name, request.table
    )
    if not catalog.columns:
        raise NotFound("Table has no visible columns")
    prompt = SchemaPrompt(
        question=request.question,
        dialect=connector.driver,
        schema_name=catalog.schema_name,
        table=catalog.table_name,
        columns=[
            ColumnInfo.model_validate(c, from_attributes=True) for c in catalog.columns
        ],
    )
    if len(prompt.model_dump_json()) > 32000:
        raise InvalidInput("This table is too large for the schema assistant")
    return prompt
