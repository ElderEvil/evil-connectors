import uuid
from datetime import datetime
from typing import Any

from evillab_kit import (
    BaseUUIDModel,
    CaseInsensitiveEnum,
    SoftDeleteMixin,
    TimeStampMixin,
)
from pydantic import BaseModel, EmailStr
from sqlalchemy import String
from sqlmodel import Field, Relationship, SQLModel


# Shared properties
class UserBase(SQLModel):
    email: EmailStr = Field(unique=True, index=True, max_length=255)
    is_active: bool = True
    is_superuser: bool = False
    full_name: str | None = Field(default=None, max_length=255)


# Properties to receive via API on creation
class UserCreate(UserBase):
    password: str = Field(min_length=8, max_length=128)


class UserRegister(SQLModel):
    email: EmailStr = Field(max_length=255)
    password: str = Field(min_length=8, max_length=128)
    full_name: str | None = Field(default=None, max_length=255)


# Properties to receive via API on update, all are optional
class UserUpdate(SQLModel):
    email: EmailStr | None = Field(default=None, max_length=255)
    is_active: bool | None = None
    is_superuser: bool | None = None
    full_name: str | None = Field(default=None, max_length=255)
    password: str | None = Field(default=None, min_length=8, max_length=128)


class UserUpdateMe(SQLModel):
    full_name: str | None = Field(default=None, max_length=255)
    email: EmailStr | None = Field(default=None, max_length=255)


class UpdatePassword(SQLModel):
    current_password: str = Field(min_length=8, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


# Database model, database table inferred from class name
class User(UserBase, BaseUUIDModel, TimeStampMixin, table=True):
    hashed_password: str
    items: list[Item] = Relationship(back_populates="owner", cascade_delete=True)
    connectors: list[Connector] = Relationship(
        back_populates="owner", cascade_delete=True
    )


# Properties to return via API, id is always required
class UserPublic(UserBase):
    id: uuid.UUID
    created_at: datetime | None = None


class UsersPublic(SQLModel):
    data: list[UserPublic]
    count: int


# Shared properties
class ItemBase(SQLModel):
    title: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=255)


# Properties to receive on item creation
class ItemCreate(ItemBase):
    pass


# Properties to receive on item update
class ItemUpdate(SQLModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=255)


# Database model, database table inferred from class name
class Item(ItemBase, BaseUUIDModel, TimeStampMixin, table=True):
    owner_id: uuid.UUID = Field(
        foreign_key="user.id", nullable=False, ondelete="CASCADE"
    )
    owner: User | None = Relationship(back_populates="items")


# Properties to return via API, id is always required
class ItemPublic(ItemBase):
    id: uuid.UUID
    owner_id: uuid.UUID
    created_at: datetime | None = None


class ItemsPublic(SQLModel):
    data: list[ItemPublic]
    count: int


# Connectors


class ConnectorDriver(CaseInsensitiveEnum):
    """Supported source drivers."""

    POSTGRES = "postgres"
    SQLITE = "sqlite"
    DUCKDB = "duckdb"


class ConnectorBase(SQLModel):
    name: str = Field(min_length=1, max_length=255)
    driver: ConnectorDriver = Field(
        default=ConnectorDriver.POSTGRES,
        sa_type=String(32),
    )
    host: str | None = Field(default=None, max_length=255)
    port: int | None = Field(default=None, ge=1, le=65535)
    database: str | None = Field(default=None, max_length=128)
    username: str | None = Field(default=None, max_length=128)
    sslmode: str | None = Field(default=None, max_length=32)
    path: str | None = Field(default=None, max_length=1024)


class ConnectorCreate(ConnectorBase):
    password: str | None = Field(default=None, max_length=512)


class ConnectorUpdate(SQLModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    driver: ConnectorDriver | None = None
    host: str | None = Field(default=None, max_length=255)
    port: int | None = Field(default=None, ge=1, le=65535)
    database: str | None = Field(default=None, max_length=128)
    username: str | None = Field(default=None, max_length=128)
    sslmode: str | None = Field(default=None, max_length=32)
    path: str | None = Field(default=None, max_length=1024)
    password: str | None = Field(default=None, max_length=512)


class Connector(
    ConnectorBase, BaseUUIDModel, TimeStampMixin, SoftDeleteMixin, table=True
):
    owner_id: uuid.UUID = Field(
        foreign_key="user.id",
        nullable=False,
        ondelete="CASCADE",
        index=True,
    )
    owner: User | None = Relationship(back_populates="connectors")
    password_encrypted: str | None = Field(default=None, max_length=2048)


class ConnectorPublic(ConnectorBase):
    id: uuid.UUID
    owner_id: uuid.UUID
    has_password: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ConnectorsPublic(SQLModel):
    data: list[ConnectorPublic]
    count: int


class ConnectorTest(SQLModel):
    connector_id: uuid.UUID | None = None
    driver: ConnectorDriver = ConnectorDriver.POSTGRES
    host: str | None = Field(default=None, max_length=255)
    port: int | None = Field(default=None, ge=1, le=65535)
    database: str | None = Field(default=None, max_length=128)
    username: str | None = Field(default=None, max_length=128)
    password: str | None = Field(default=None, max_length=512)
    sslmode: str | None = Field(default=None, max_length=32)
    path: str | None = Field(default=None, max_length=1024)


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


# Generic message
class Message(SQLModel):
    message: str


# JSON payload containing access token
class Token(SQLModel):
    access_token: str
    token_type: str = "bearer"


# Contents of JWT token
class TokenPayload(SQLModel):
    sub: str | None = None


class NewPassword(SQLModel):
    token: str
    new_password: str = Field(min_length=8, max_length=128)
