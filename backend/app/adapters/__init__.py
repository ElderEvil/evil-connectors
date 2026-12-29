"""Source adapter registry."""

from app.adapters.base import AdapterError, ConnectionConfig, SourceAdapter
from app.adapters.duckdb import DuckDBAdapter
from app.adapters.postgres import PostgresAdapter
from app.adapters.sql import validate_read_only_sql, validate_single_statement
from app.adapters.sqlite import SQLiteAdapter
from app.models import ConnectorDriver

ADAPTERS: dict[ConnectorDriver, type[SourceAdapter]] = {
    ConnectorDriver.POSTGRES: PostgresAdapter,
    ConnectorDriver.SQLITE: SQLiteAdapter,
    ConnectorDriver.DUCKDB: DuckDBAdapter,
}


def build_adapter(driver: ConnectorDriver, config: ConnectionConfig) -> SourceAdapter:
    """Build the adapter for a connector driver."""
    adapter_cls = ADAPTERS.get(driver)
    if adapter_cls is None:
        raise AdapterError(f"Unsupported connector driver: {driver}")
    return adapter_cls(config=config)  # type: ignore[call-arg]


__all__ = [
    "ADAPTERS",
    "AdapterError",
    "ConnectionConfig",
    "DuckDBAdapter",
    "PostgresAdapter",
    "SQLiteAdapter",
    "SourceAdapter",
    "build_adapter",
    "validate_read_only_sql",
    "validate_single_statement",
]
