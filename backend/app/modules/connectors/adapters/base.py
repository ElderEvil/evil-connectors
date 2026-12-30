"""Source adapter contracts shared by all connector drivers."""

from dataclasses import dataclass
from typing import Protocol

from evillab_kit import DomainError

from app.modules.connectors.schemas import (
    CatalogColumn,
    CatalogTable,
    ConnectionTestResult,
    QueryResult,
    StatementResult,
    TableRowsResult,
)


class AdapterError(DomainError):
    """A user-facing error raised by a source adapter operation."""


@dataclass(frozen=True)
class ConnectionConfig:
    """Resolved connection settings (plaintext password ready for the driver)."""

    host: str | None = None
    port: int | None = 5432
    database: str | None = None
    username: str | None = None
    password: str | None = None
    sslmode: str | None = None
    path: str | None = None


class SourceAdapter(Protocol):
    """Adapter interface for a data source."""

    def test_connection(self) -> ConnectionTestResult: ...

    def list_schemas(self) -> list[str]: ...

    def list_tables(self, schema: str) -> list[CatalogTable]: ...

    def list_columns(self, schema: str, table: str) -> list[CatalogColumn]: ...

    def fetch_rows(
        self,
        schema: str,
        table: str,
        *,
        limit: int,
        offset: int,
    ) -> TableRowsResult: ...

    def execute_query(self, sql_text: str, *, max_rows: int) -> QueryResult: ...

    def execute_statement(
        self, sql_text: str, *, max_rows: int = 500
    ) -> StatementResult: ...
