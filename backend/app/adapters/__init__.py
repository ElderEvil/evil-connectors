"""Source adapter registry."""

from app.adapters.base import AdapterError, ConnectionConfig, SourceAdapter
from app.adapters.postgres import PostgresAdapter, validate_read_only_sql
from app.models import ConnectorDriver

ADAPTERS: dict[ConnectorDriver, type[PostgresAdapter]] = {
    ConnectorDriver.POSTGRES: PostgresAdapter,
}


def build_adapter(driver: ConnectorDriver, config: ConnectionConfig) -> SourceAdapter:
    """Build the read-only adapter for a connector driver."""
    adapter_cls = ADAPTERS.get(driver)
    if adapter_cls is None:
        raise AdapterError(f"Unsupported connector driver: {driver}")
    return adapter_cls(config=config)


__all__ = [
    "ADAPTERS",
    "AdapterError",
    "ConnectionConfig",
    "PostgresAdapter",
    "SourceAdapter",
    "build_adapter",
    "validate_read_only_sql",
]
