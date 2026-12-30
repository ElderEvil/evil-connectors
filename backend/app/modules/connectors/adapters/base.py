"""Source adapter contracts shared by all connector drivers."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from evillab_kit import DomainError

from app.modules.connectors.schemas import (
    CatalogColumn,
    CatalogTable,
    ConnectionTestResult,
    ForeignKey,
    QueryResult,
    StatementResult,
    TableRowsResult,
)
from app.modules.documents.schemas import DocumentPage, FindDocuments
from app.modules.keyvalue.schemas import KeyInfo, KeyPage, KeyPreview
from app.modules.storage.schemas import ObjectDetails, ObjectPage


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
    endpoint: str | None = None
    region: str | None = None
    access_key_id: str | None = None


@dataclass(frozen=True)
class ReadWindow:
    column: str
    after: int | None

    # Fetch one extra row to detect a duplicate at the page boundary.
    page_size = 1000

    @property
    def params(self) -> tuple[int, ...]:
        return () if self.after is None else (self.after,)


class SourceAdapter(Protocol):
    """Adapter interface for a data source."""

    def test_connection(self) -> ConnectionTestResult: ...


@runtime_checkable
class SQLAdapter(SourceAdapter, Protocol):
    def foreign_keys(self, schema: str) -> list[ForeignKey]: ...
    def append_rows(
        self, target: str, data: QueryResult, *, upsert_key: str | None = None
    ) -> None: ...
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

    def execute_query(
        self, sql_text: str, *, max_rows: int, window: ReadWindow | None = None
    ) -> QueryResult: ...

    def execute_statement(
        self, sql_text: str, *, max_rows: int = 500
    ) -> StatementResult: ...


@runtime_checkable
class ObjectStorageAdapter(SourceAdapter, Protocol):
    def buckets(self) -> list[str]: ...
    def objects(
        self, bucket: str, prefix: str, token: str | None, limit: int
    ) -> ObjectPage: ...
    def details(self, bucket: str, key: str) -> ObjectDetails: ...
    def download(self, bucket: str, key: str, etag: str) -> Iterator[bytes]: ...
    def upload(self, bucket: str, key: str, data: bytes) -> None: ...
    def rename(self, bucket: str, key: str, destination: str, etag: str) -> None: ...
    def delete(self, bucket: str, key: str, etag: str) -> None: ...


@runtime_checkable
class KeyValueAdapter(SourceAdapter, Protocol):
    def scan(self, pattern: str, cursor: int) -> KeyPage: ...
    def preview(self, key: bytes) -> KeyPreview: ...
    def expire(self, key: bytes, seconds: int | None) -> KeyInfo: ...


@runtime_checkable
class DocumentAdapter(SourceAdapter, Protocol):
    def collections(self) -> list[str]: ...
    def find_documents(self, body: FindDocuments) -> DocumentPage: ...
