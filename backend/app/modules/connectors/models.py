import uuid
from typing import TYPE_CHECKING

from evillab_kit import (
    BaseUUIDModel,
    CaseInsensitiveEnum,
    SoftDeleteMixin,
    TimeStampMixin,
)
from sqlalchemy import String
from sqlmodel import Field, Relationship, SQLModel

if TYPE_CHECKING:
    from app.models import User


class ConnectorDriver(CaseInsensitiveEnum):
    """Supported source drivers."""

    CLICKHOUSE = "clickhouse"
    REDIS = "redis"
    KAFKA = "kafka"
    LINUX_HEALTH = "linux_health"
    KUBERNETES = "kubernetes"
    MONGODB = "mongodb"
    MYSQL = "mysql"
    MARIADB = "mariadb"
    POSTGRES = "postgres"
    TURSO = "turso"
    SQLITE = "sqlite"
    DUCKDB = "duckdb"
    S3 = "s3"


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
    endpoint: str | None = Field(default=None, max_length=512)
    region: str | None = Field(default=None, max_length=64)
    access_key_id: str | None = Field(default=None, max_length=128)


class Connector(
    ConnectorBase, BaseUUIDModel, TimeStampMixin, SoftDeleteMixin, table=True
):
    owner_id: uuid.UUID = Field(
        foreign_key="user.id",
        nullable=False,
        ondelete="CASCADE",
        index=True,
    )
    owner: User = Relationship(back_populates="connectors")
    password_encrypted: str | None = Field(default=None, max_length=8192)
