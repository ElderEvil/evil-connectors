"""SQLite source adapter (file-backed)."""

import sqlite3
import time
from abc import ABC, abstractmethod
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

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


class SQLiteCatalog(ABC):
    """Shared SQLite and libSQL catalog queries."""

    @abstractmethod
    def _read_all(self, query: str) -> list[tuple[Any, ...]]: ...

    def list_schemas(self) -> list[str]:
        rows = self._read_all("PRAGMA database_list")
        return [str(row[1]) for row in rows if str(row[1]) != "temp"]

    def list_tables(self, schema: str) -> list[CatalogTable]:
        query = (
            f"SELECT name, type FROM {_quote_identifier(schema)}.sqlite_master "
            "WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' "
            "ORDER BY name"
        )
        rows = self._read_all(query)
        return [
            CatalogTable(
                schema_name=schema,
                name=str(name),
                kind="view" if table_type == "view" else "table",
            )
            for name, table_type in rows
        ]

    def list_columns(self, schema: str, table: str) -> list[CatalogColumn]:
        query = (
            f"PRAGMA {_quote_identifier(schema)}.table_info({_quote_identifier(table)})"
        )
        rows = self._read_all(query)
        columns: list[CatalogColumn] = []
        for cid, name, data_type, notnull, default, pk in rows:
            columns.append(
                CatalogColumn(
                    name=str(name),
                    data_type=str(data_type) if data_type else "ANY",
                    nullable=not bool(notnull),
                    default=None if default is None else str(default),
                    is_primary_key=bool(pk),
                    primary_key_position=pk or None,
                    ordinal_position=int(cid) + 1,
                )
            )
        return columns

    def foreign_keys(self, schema: str) -> list[ForeignKey]:
        if schema != "main":
            return []
        return relationships(
            self._read_all("""
        SELECT f.id,t.name,f."from",'main',coalesce(p.name,f."table"),
               coalesce(f."to",pk.name,'(primary key)')
        FROM sqlite_schema t JOIN pragma_foreign_key_list(t.name) f
        LEFT JOIN sqlite_schema p ON p.type='table' AND p.name=f."table" COLLATE NOCASE
        LEFT JOIN pragma_table_info(f."table") pk ON pk.pk=f.seq+1
        WHERE t.type='table'
        ORDER BY t.name,f.id,f.seq
        """)
        )


@dataclass(frozen=True)
class SQLiteAdapter(SQLiteCatalog):
    """SQLite adapter backed by the stdlib sqlite3 module."""

    config: ConnectionConfig

    def _path(self) -> str:
        raw = (self.config.path or "").strip()
        if not raw:
            raise AdapterError("SQLite database file path is required")
        if raw == ":memory:":
            raise AdapterError("In-memory SQLite databases are not supported")
        return str(Path(raw).expanduser())

    def _connect(self, *, read_only: bool = False) -> sqlite3.Connection:
        path = self._path()
        if read_only and not Path(path).is_file():
            raise AdapterError(f"SQLite database file not found: {path}")
        conn = sqlite3.connect(path, timeout=5.0)
        conn.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
        conn.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)
        conn.set_authorizer(
            lambda action, *_: (
                sqlite3.SQLITE_DENY
                if action == sqlite3.SQLITE_ATTACH
                else sqlite3.SQLITE_OK
            )
        )
        if read_only:
            conn.execute("PRAGMA query_only = ON")
        return conn

    def test_connection(self) -> ConnectionTestResult:
        start = time.perf_counter()
        try:
            with closing(self._connect()) as conn:
                row = conn.execute("SELECT sqlite_version()").fetchone()
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            version = str(row[0]) if row else "unknown"
            return ConnectionTestResult(
                ok=True,
                message="Connection successful",
                latency_ms=latency_ms,
                server_version=f"SQLite {version}",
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
        params: tuple[Any, ...] | None = None,
    ) -> list[tuple[Any, ...]]:
        try:
            with closing(self._connect(read_only=True)) as conn:
                cursor = conn.execute(query, params or ())
                return list(cursor.fetchall())
        except sqlite3.Error as exc:
            raise AdapterError(error_message(exc)) from exc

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
            with closing(self._connect(read_only=True)) as conn:
                cursor = conn.execute(statement, (limit + 1, offset))
                rows = [
                    [json_value(value) for value in row]
                    for row in cursor.fetchmany(limit + 1)
                ]
                columns = [desc[0] for desc in cursor.description or []]
        except sqlite3.Error as exc:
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
            with closing(self._connect(read_only=True)) as conn:
                cursor = conn.execute(statement, params)
                columns = [desc[0] for desc in cursor.description or []]
                rows = [
                    [json_value(value) for value in row]
                    for row in cursor.fetchmany(max_rows + 1)
                ]
        except sqlite3.Error as exc:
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
            with closing(self._connect()) as conn:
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
                # SQLite requires RETURNING statements to finish before commit.
                cursor.close()
                if len(rows) > max_rows and affected_rows is not None:
                    affected_rows = conn.execute("SELECT changes()").fetchone()[0]
                conn.commit()
        except sqlite3.Error as exc:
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
        with closing(self._connect()) as conn, conn:
            conn.executemany(
                (
                    insert_sql(target, data.columns, "?")
                    + conflict_clause(data.columns, upsert_key)
                ),
                data.rows,
            )
