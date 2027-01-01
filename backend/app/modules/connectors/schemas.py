import uuid
from datetime import datetime
from typing import Any, Literal

from evillab_kit import Page
from pydantic import BaseModel
from pydantic import Field as Value
from sqlmodel import Field, SQLModel

from app.modules.connectors.models import ConnectorBase, ConnectorDriver


class ConnectorCreate(ConnectorBase):
    password: str | None = Field(default=None, max_length=4096)


class ConnectorUpdate(SQLModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    driver: ConnectorDriver | None = None
    host: str | None = Field(default=None, max_length=255)
    port: int | None = Field(default=None, ge=1, le=65535)
    database: str | None = Field(default=None, max_length=128)
    username: str | None = Field(default=None, max_length=128)
    sslmode: str | None = Field(default=None, max_length=32)
    path: str | None = Field(default=None, max_length=1024)
    endpoint: str | None = Field(default=None, max_length=512)
    region: str | None = Field(default=None, max_length=64)
    access_key_id: str | None = Field(default=None, max_length=128)
    password: str | None = Field(default=None, max_length=4096)


class ConnectorPublic(ConnectorBase):
    assistant_enabled: bool = False
    can_write: bool
    can_manage: bool
    id: uuid.UUID
    owner_id: uuid.UUID
    has_password: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ConnectorsPublic(Page[ConnectorPublic]):
    pass


class ConnectorTest(SQLModel):
    connector_id: uuid.UUID | None = None
    driver: ConnectorDriver = ConnectorDriver.POSTGRES
    host: str | None = Field(default=None, max_length=255)
    port: int | None = Field(default=None, ge=1, le=65535)
    database: str | None = Field(default=None, max_length=128)
    username: str | None = Field(default=None, max_length=128)
    password: str | None = Field(default=None, max_length=4096)
    sslmode: str | None = Field(default=None, max_length=32)
    path: str | None = Field(default=None, max_length=1024)
    endpoint: str | None = Field(default=None, max_length=512)
    region: str | None = Field(default=None, max_length=64)
    access_key_id: str | None = Field(default=None, max_length=128)


class ConnectionTestResult(BaseModel):
    ok: bool
    message: str
    latency_ms: float | None = None
    server_version: str | None = None


# Catalog & query results


class CatalogSchemasPublic(BaseModel):
    schemas: list[str]


class CatalogTable(BaseModel):
    schema_name: str
    name: str
    kind: str


class CatalogTablesPublic(BaseModel):
    schema_name: str
    tables: list[CatalogTable]


class CatalogColumn(BaseModel):
    name: str
    data_type: str
    nullable: bool
    default: str | None = None
    is_primary_key: bool = False
    primary_key_position: int | None = None
    ordinal_position: int


class CatalogColumnsPublic(BaseModel):
    schema_name: str
    table_name: str
    columns: list[CatalogColumn]


class QueryRequest(BaseModel):
    sql: str = Field(min_length=1, max_length=100_000)
    max_rows: int = Field(default=500, ge=1, le=2000)


class QueryResult(BaseModel):
    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    truncated: bool = False
    duration_ms: float


class TableRowsResult(QueryResult):
    limit: int
    offset: int


class ExecuteRequest(BaseModel):
    sql: str = Field(min_length=1, max_length=100_000)


class StatementResult(BaseModel):
    command: str
    affected_rows: int | None = None
    columns: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)
    row_count: int = 0
    truncated: bool = False
    duration_ms: float


class ForeignKey(BaseModel):
    name: str
    table: str
    columns: list[str]
    referenced_schema: str
    referenced_table: str
    referenced_columns: list[str]


class Relationships(BaseModel):
    schema_name: str
    foreign_keys: list[ForeignKey]


class EditColumn(BaseModel):
    name: str
    data_type: str
    primary: bool
    read_only: str | None
    nullable: bool
    has_default: bool


class OriginalRow(BaseModel, extra="forbid"):
    version: str
    cells: list[str | None]


LinkAction = Literal["cascade", "set null", "set default"]


class IncomingLink(BaseModel):
    table: str
    columns: list[str]
    on_delete: LinkAction | None
    on_update: LinkAction | None


class EditPage(BaseModel):
    links: list[IncomingLink]
    revision: str
    columns: list[EditColumn]
    rows: list[OriginalRow]
    more: bool


class RowChange(BaseModel, extra="forbid"):
    kind: Literal["insert", "update", "delete"]
    original: OriginalRow | None
    values: dict[str, str | None]


class RowBatch(BaseModel, extra="forbid"):
    revision: str
    changes: list[RowChange] = Value(min_length=1, max_length=50)
