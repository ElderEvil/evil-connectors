"""Shared result and catalog handling for backtick-quoted SQL servers."""

from abc import ABC, abstractmethod
from time import perf_counter

from app.modules.connectors.adapters.base import (
    AdapterError,
    ConnectionConfig,
    ReadWindow,
)
from app.modules.connectors.adapters.sql import (
    validate_read_only_sql,
    validate_single_statement,
    window_sql,
)
from app.modules.connectors.schemas import (
    CatalogColumn,
    CatalogTable,
    ConnectionTestResult,
    QueryResult,
    StatementResult,
    TableRowsResult,
)


class ServerAdapter(ABC):
    watermark_marker = "%(ec_mark)s"

    def __init__(self, config: ConnectionConfig):
        self.config = config

    @abstractmethod
    def run(
        self,
        statement: str,
        limit: int,
        params: dict[str, str | int] | None = None,
        *,
        write: bool = False,
    ) -> StatementResult: ...

    def test_connection(self) -> ConnectionTestResult:
        start = perf_counter()
        try:
            result = self.run("SELECT version()", 1)
            return ConnectionTestResult(
                ok=True,
                message="Connected",
                server_version=str(result.rows[0][0]),
                latency_ms=result.duration_ms,
            )
        except AdapterError as exc:
            return ConnectionTestResult(
                ok=False, message=str(exc), latency_ms=(perf_counter() - start) * 1000
            )

    def catalog(self, sql: str, **params: str | int) -> list[list]:
        result = self.run(sql, 10000, params)
        if result.truncated:
            raise AdapterError("Catalog exceeds 10,000 entries")
        return result.rows

    def list_schemas(self) -> list[str]:
        return [row[0] for row in self.catalog(self.schemas_sql)]

    def list_tables(self, schema: str) -> list[CatalogTable]:
        return [
            CatalogTable(schema_name=schema, name=name, kind=kind)
            for name, kind in self.catalog(self.tables_sql, db=schema)
        ]

    def list_columns(self, schema: str, table: str) -> list[CatalogColumn]:
        return [
            CatalogColumn(
                name=name,
                data_type=typ,
                nullable=nullable,
                default=default,
                is_primary_key=bool(pk),
                primary_key_position=key_position or None,
                ordinal_position=pos,
            )
            for name, typ, nullable, default, pk, pos, key_position in self.catalog(
                self.columns_sql, db=schema, tbl=table
            )
        ]

    schemas_sql: str
    tables_sql: str
    columns_sql: str

    def fetch_rows(
        self, schema: str, table: str, *, limit: int, offset: int
    ) -> TableRowsResult:
        def quote(value: str) -> str:
            if "\\" in value or "\x00" in value:
                raise AdapterError("Unsupported identifier")
            return "`" + value.replace("`", "``") + "`"

        data = self.run(
            f"SELECT * FROM {quote(schema)}.{quote(table)} LIMIT {int(limit) + 1} OFFSET {int(offset)}",
            limit,
        )
        return TableRowsResult(**data.model_dump(), limit=limit, offset=offset)

    def execute_query(
        self, sql_text: str, *, max_rows: int, window: ReadWindow | None = None
    ) -> QueryResult:
        sql = validate_read_only_sql(sql_text)
        params = None
        if window:
            sql = window_sql(sql, window, self.watermark_marker, backticks=True)
            if window.after is not None:
                params = {"ec_mark": window.after}
        return QueryResult(**self.run(sql, max_rows, params).model_dump())

    def execute_statement(
        self, sql_text: str, *, max_rows: int = 500
    ) -> StatementResult:
        return self.run(validate_single_statement(sql_text), max_rows, write=True)
