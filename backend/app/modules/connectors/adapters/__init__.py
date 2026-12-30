"""Source adapter registry."""

from collections.abc import Callable

from app.modules.connectors.adapters.base import (
    AdapterError,
    ConnectionConfig,
    KeyValueAdapter,
    ObjectStorageAdapter,
    SourceAdapter,
    SQLAdapter,
)
from app.modules.connectors.adapters.clickhouse import ClickHouseAdapter
from app.modules.connectors.adapters.duckdb import DuckDBAdapter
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

ADAPTERS: dict[ConnectorDriver, Callable[[ConnectionConfig], SourceAdapter]] = {
    ConnectorDriver.CLICKHOUSE: ClickHouseAdapter,
    ConnectorDriver.MYSQL: MySQLAdapter,
    ConnectorDriver.MARIADB: MySQLAdapter,
    ConnectorDriver.REDIS: RedisAdapter,
    ConnectorDriver.S3: S3Adapter,
    ConnectorDriver.POSTGRES: PostgresAdapter,
    ConnectorDriver.SQLITE: SQLiteAdapter,
    ConnectorDriver.TURSO: TursoAdapter,
    ConnectorDriver.DUCKDB: DuckDBAdapter,
}


def build_adapter(driver: ConnectorDriver, config: ConnectionConfig) -> SourceAdapter:
    """Build the adapter for a connector driver."""
    adapter_cls = ADAPTERS.get(driver)
    if adapter_cls is None:
        raise AdapterError(f"Unsupported connector driver: {driver}")
    return adapter_cls(config)


__all__ = [
    "ADAPTERS",
    "AdapterError",
    "ConnectionConfig",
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
