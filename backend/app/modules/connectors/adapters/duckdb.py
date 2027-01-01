"""DuckDB source adapter (file-backed)."""

import time
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb
from filelock import FileLock, Timeout

from app.modules.connectors.adapters.base import (
    AdapterError,
    ConnectionConfig,
    ReadWindow,
)
from app.modules.connectors.adapters.relationships import relationships
from app.modules.connectors.adapters.sql import (
    conflict_clause,
    error_message,
    first_keyword,
    insert_sql,
    json_value,
    validate_read_only_sql,
    validate_single_statement,
    window_sql,
)
from app.modules.connectors.schemas import (
    CatalogColumn,
    CatalogTable,
    ConnectionTestResult,
    ForeignKey,
    QueryResult,
    StatementResult,
    TableRowsResult,
)


def _quote_identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


@dataclass(frozen=True)
class DuckDBAdapter:
    """DuckDB adapter backed by the duckdb Python package."""

    config: ConnectionConfig

    def _path(self) -> str:
        raw = (self.config.path or "").strip()
        if not raw:
            raise AdapterError("DuckDB database file path is required")
        if raw == ":memory:":
            raise AdapterError("In-memory DuckDB databases are not supported")
        return str(Path(raw).expanduser())

    @contextmanager
    def _connect(
        self, *, read_only: bool = False
    ) -> Generator[duckdb.DuckDBPyConnection]:
        # Coordinate API processes and the pipeline worker on the same volume.
        # Hold the guard until DuckDB has closed the file, including on errors.
        path = self._path()
        guard = FileLock(path + ".lock")
        try:
            guard.acquire(timeout=5)
        except Timeout as exc:
            raise AdapterError("DuckDB database is busy. Try again later.") from exc
        except OSError as exc:
            raise AdapterError("Cannot lock the DuckDB database.") from exc
        try:
            if read_only and not Path(path).is_file():
                raise AdapterError(f"DuckDB database file not found: {path}")
            with closing(
                duckdb.connect(
                    database=path,
                    read_only=read_only,
                    config={
                        "enable_external_access": False,
                        "lock_configuration": True,
                    },
                )
            ) as conn:
                yield conn
        finally:
            guard.release()

    def test_connection(self) -> ConnectionTestResult:
        start = time.perf_counter()
        try:
            with self._connect() as conn:
                row = conn.execute("SELECT version()").fetchone()
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            version = str(row[0]) if row else "unknown"
            return ConnectionTestResult(
                ok=True,
                message="Connection successful",
                latency_ms=latency_ms,
                server_version=f"DuckDB {version}",
            )
        except Exception as exc:
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            return ConnectionTestResult(
                ok=False,
                message=error_message(exc),
                latency_ms=latency_ms,
            )

    def _read_all(
        self,
        query: str,
        params: list[Any] | tuple[Any, ...] | None = None,
    ) -> list[tuple[Any, ...]]:
        try:
            with self._connect(read_only=True) as conn:
                cursor = conn.execute(query, params or [])
                return list(cursor.fetchall())
        except duckdb.Error as exc:
            raise AdapterError(error_message(exc)) from exc

    def list_schemas(self) -> list[str]:
        rows = self._read_all(
            """
            SELECT DISTINCT schema_name
            FROM information_schema.schemata
            WHERE schema_name NOT LIKE 'pg\\_%%'
              AND schema_name <> 'information_schema'
              AND schema_name <> 'temp'
            ORDER BY schema_name
            """
        )
        return [str(row[0]) for row in rows]

    def list_tables(self, schema: str) -> list[CatalogTable]:
        rows = self._read_all(
            """
            SELECT table_schema, table_name, table_type
            FROM information_schema.tables
            WHERE table_schema = ?
            ORDER BY table_name
            """,
            [schema],
        )
        tables: list[CatalogTable] = []
        for schema_name, table_name, table_type in rows:
            kind = (
                "view"
                if str(table_type) == "VIEW"
                else "table"
                if str(table_type) == "BASE TABLE"
                else str(table_type).lower()
            )
            tables.append(
                CatalogTable(
                    schema_name=str(schema_name),
                    name=str(table_name),
                    kind=kind,
                )
            )
        return tables

    def list_columns(self, schema: str, table: str) -> list[CatalogColumn]:
        rows = self._read_all(
            """
            SELECT
                c.column_name,
                c.data_type,
                c.is_nullable,
                c.column_default,
                c.ordinal_position,
                (
                    SELECT kcu.ordinal_position
                    FROM information_schema.table_constraints tc
                    JOIN information_schema.key_column_usage kcu
                      ON tc.constraint_name = kcu.constraint_name
                     AND tc.table_schema = kcu.table_schema
                     AND tc.table_name = kcu.table_name
                    WHERE tc.table_schema = c.table_schema
                      AND tc.table_name = c.table_name
                      AND tc.constraint_type = 'PRIMARY KEY'
                      AND kcu.column_name = c.column_name
                ) AS key_position
            FROM information_schema.columns c
            WHERE c.table_schema = ? AND c.table_name = ?
            ORDER BY c.ordinal_position
            """,
            [schema, table],
        )
        return [
            CatalogColumn(
                name=str(column_name),
                data_type=str(data_type),
                nullable=str(is_nullable).upper() == "YES",
                default=None if column_default is None else str(column_default),
                is_primary_key=bool(key_position),
                primary_key_position=key_position,
                ordinal_position=int(ordinal_position),
            )
            for (
                column_name,
                data_type,
                is_nullable,
                column_default,
                ordinal_position,
                key_position,
            ) in rows
        ]

    def fetch_rows(
        self,
        schema: str,
        table: str,
        *,
        limit: int,
        offset: int,
    ) -> TableRowsResult:
        statement = (
            f"SELECT * FROM {_quote_identifier(schema)}.{_quote_identifier(table)} "
            "LIMIT ? OFFSET ?"
        )
        start = time.perf_counter()
        try:
            with self._connect(read_only=True) as conn:
                cursor = conn.execute(statement, [limit + 1, offset])
                columns = [desc[0] for desc in cursor.description or []]
                rows = [
                    [json_value(value) for value in row]
                    for row in cursor.fetchmany(limit + 1)
                ]
        except duckdb.Error as exc:
            raise AdapterError(error_message(exc)) from exc
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        truncated = len(rows) > limit
        if truncated:
            rows = rows[:limit]
        return TableRowsResult(
            columns=columns,
            rows=rows,
            row_count=len(rows),
            truncated=truncated,
            duration_ms=duration_ms,
            limit=limit,
            offset=offset,
        )

    def execute_query(
        self, sql_text: str, *, max_rows: int, window: ReadWindow | None = None
    ) -> QueryResult:
        statement = validate_read_only_sql(sql_text)
        params = ()
        if window:
            statement = window_sql(statement, window, "?")
            params = window.params
        start = time.perf_counter()
        try:
            with self._connect(read_only=True) as conn:
                cursor = conn.execute(statement, params)
                columns = [desc[0] for desc in cursor.description or []]
                rows = [
                    [json_value(value) for value in row]
                    for row in cursor.fetchmany(max_rows + 1)
                ]
        except duckdb.Error as exc:
            raise AdapterError(error_message(exc)) from exc
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        truncated = len(rows) > max_rows
        if truncated:
            rows = rows[:max_rows]
        return QueryResult(
            columns=columns,
            rows=rows,
            row_count=len(rows),
            truncated=truncated,
            duration_ms=duration_ms,
        )

    def execute_statement(
        self, sql_text: str, *, max_rows: int = 500
    ) -> StatementResult:
        statement = validate_single_statement(sql_text)
        start = time.perf_counter()
        try:
            with self._connect() as conn:
                cursor = conn.execute(statement)
                if cursor.description:
                    columns = [desc[0] for desc in cursor.description]
                    rows = [
                        [json_value(value) for value in row]
                        for row in cursor.fetchmany(max_rows + 1)
                    ]
                else:
                    columns = []
                    rows = []
                affected_rows = (
                    cursor.rowcount
                    if cursor.rowcount is not None and cursor.rowcount >= 0
                    else None
                )
        except duckdb.Error as exc:
            raise AdapterError(error_message(exc)) from exc
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        truncated = len(rows) > max_rows
        if truncated:
            rows = rows[:max_rows]
        return StatementResult(
            command=first_keyword(statement).upper() or "SQL",
            affected_rows=affected_rows,
            columns=columns,
            rows=rows,
            row_count=len(rows),
            truncated=truncated,
            duration_ms=duration_ms,
        )

    def append_rows(
        self, target: str, data: QueryResult, *, upsert_key: str | None = None
    ) -> None:
        with self._connect() as conn:
            conn.begin()
            conn.executemany(
                (
                    insert_sql(target, data.columns, "?")
                    + conflict_clause(data.columns, upsert_key)
                ),
                data.rows,
            )
            conn.commit()

    def foreign_keys(self, schema: str) -> list[ForeignKey]:
        return relationships(
            self._read_all(
                """
        SELECT constraint_name,table_name,unnest(constraint_column_names),
               schema_name,referenced_table,unnest(referenced_column_names)
        FROM duckdb_constraints()
        WHERE schema_name=? AND constraint_type='FOREIGN KEY'
        """,
                [schema],
            )
        )
