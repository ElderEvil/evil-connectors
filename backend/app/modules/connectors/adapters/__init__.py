"""Source adapter registry."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from app.modules.connectors.adapters.base import (
    AdapterError,
    ConnectionConfig,
    DocumentAdapter,
    KeyValueAdapter,
    ObjectStorageAdapter,
    SourceAdapter,
    SQLAdapter,
)
from app.modules.connectors.adapters.clickhouse import ClickHouseAdapter
from app.modules.connectors.adapters.duckdb import DuckDBAdapter
from app.modules.connectors.adapters.kafka import KafkaAdapter
from app.modules.connectors.adapters.kubernetes import KubernetesAdapter
from app.modules.connectors.adapters.linux_health import LinuxHealthAdapter
from app.modules.connectors.adapters.mongodb import MongoAdapter
from app.modules.connectors.adapters.mysql import MySQLAdapter
from app.modules.connectors.adapters.postgres import PostgresAdapter
from app.modules.connectors.adapters.redis import RedisAdapter
from app.modules.connectors.adapters.s3 import S3Adapter
from app.modules.connectors.adapters.sql import (
    validate_read_only_sql,
    validate_single_statement,
)
from app.modules.connectors.adapters.sqlite import SQLiteAdapter
from app.modules.connectors.adapters.turso import TursoAdapter
from app.modules.connectors.models import ConnectorDriver


@dataclass(frozen=True)
class DriverSpec:
    label: str
    adapter: Callable[[ConnectionConfig], SourceAdapter]
    form: Literal[
        "server",
        "file",
        "storage",
        "redis",
        "turso",
        "mongodb",
        "kafka",
        "kubernetes",
        "linux_health",
    ]
    port: int | None = None
    tls_port: int | None = None
    short_label: str | None = None
    upsert: bool = False

    @property
    def catalog(self) -> bool:
        return self.form in {"server", "file", "turso"}

    @property
    def query(self) -> bool:
        return self.catalog or self.form == "storage"

    @property
    def fixed_driver(self) -> bool:
        return self.form not in {"server", "file"}


DRIVERS = {
    ConnectorDriver.LINUX_HEALTH: DriverSpec(
        "Linux health", LinuxHealthAdapter, "linux_health"
    ),
    ConnectorDriver.KUBERNETES: DriverSpec(
        "Kubernetes / Prowler",
        KubernetesAdapter,
        "kubernetes",
        short_label="Kubernetes",
    ),
    ConnectorDriver.S3: DriverSpec(
        "RustFS / S3", S3Adapter, "storage", short_label="S3"
    ),
    ConnectorDriver.KAFKA: DriverSpec(
        "Kafka / Redpanda", KafkaAdapter, "kafka", short_label="Kafka"
    ),
    ConnectorDriver.MONGODB: DriverSpec("MongoDB", MongoAdapter, "mongodb"),
    ConnectorDriver.REDIS: DriverSpec("Redis", RedisAdapter, "redis", 6379),
    ConnectorDriver.CLICKHOUSE: DriverSpec(
        "ClickHouse", ClickHouseAdapter, "server", 8123, 8443
    ),
    ConnectorDriver.MYSQL: DriverSpec("MySQL", MySQLAdapter, "server", 3306),
    ConnectorDriver.MARIADB: DriverSpec("MariaDB", MySQLAdapter, "server", 3306),
    ConnectorDriver.POSTGRES: DriverSpec(
        "PostgreSQL", PostgresAdapter, "server", 5432, upsert=True
    ),
    ConnectorDriver.TURSO: DriverSpec(
        "Turso / libSQL", TursoAdapter, "turso", short_label="Turso", upsert=True
    ),
    ConnectorDriver.SQLITE: DriverSpec("SQLite", SQLiteAdapter, "file", upsert=True),
    ConnectorDriver.DUCKDB: DriverSpec("DuckDB", DuckDBAdapter, "file", upsert=True),
}


def build_adapter(driver: ConnectorDriver, config: ConnectionConfig) -> SourceAdapter:
    """Build the adapter for a connector driver."""
    spec = DRIVERS.get(driver)
    if spec is None:
        raise AdapterError(f"Unsupported connector driver: {driver}")
    return spec.adapter(config)


__all__ = [
    "DRIVERS",
    "AdapterError",
    "ConnectionConfig",
    "DocumentAdapter",
    "DuckDBAdapter",
    "PostgresAdapter",
    "SQLiteAdapter",
    "SourceAdapter",
    "SQLAdapter",
    "ObjectStorageAdapter",
    "KeyValueAdapter",
    "S3Adapter",
    "build_adapter",
    "validate_read_only_sql",
    "validate_single_statement",
]
