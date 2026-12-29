"""PostgreSQL source adapter.

Connections are opened read-only (`default_transaction_read_only=on`) with a
bounded `statement_timeout`, and arbitrary SQL is limited to a single
read-only statement before it reaches the server.
"""

import re
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from datetime import time as dt_time
from decimal import Decimal
from typing import Any

import psycopg
from psycopg import sql

from app.adapters.base import AdapterError, ConnectionConfig
from app.models import (
    CatalogColumn,
    CatalogTable,
    ConnectionTestResult,
    QueryResult,
    TableRowsResult,
)

_READ_ONLY_KEYWORDS = ("select", "with", "table", "values", "show", "explain")
_CONNECT_TIMEOUT = 5
_STATEMENT_TIMEOUT_MS = 15_000
_MAX_ERROR_LENGTH = 500


def _json_value(value: Any) -> Any:
    """Convert a psycopg value into something JSON-serializable."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date, dt_time)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).hex()
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    return str(value)


def _error_message(exc: BaseException) -> str:
    message = " ".join(str(exc).split()) or exc.__class__.__name__
    if len(message) > _MAX_ERROR_LENGTH:
        return f"{message[: _MAX_ERROR_LENGTH - 1]}…"
    return message


def _skip_whitespace_and_comments(sql_text: str, index: int) -> int:
    length = len(sql_text)
    while index < length:
        if sql_text[index].isspace():
            index += 1
            continue
        if sql_text.startswith("--", index):
            newline = sql_text.find("\n", index)
            index = length if newline == -1 else newline + 1
            continue
        if sql_text.startswith("/*", index):
            end = sql_text.find("*/", index + 2)
            index = length if end == -1 else end + 2
            continue
        break
    return index


def _semicolon_positions(sql_text: str) -> Iterator[int]:
    """Yield top-level semicolon offsets, skipping strings, comments and dollar quotes."""
    length = len(sql_text)
    index = 0
    while index < length:
        char = sql_text[index]
        if char == "-" and sql_text.startswith("--", index):
            newline = sql_text.find("\n", index)
            index = length if newline == -1 else newline + 1
            continue
        if char == "/" and sql_text.startswith("/*", index):
            end = sql_text.find("*/", index + 2)
            index = length if end == -1 else end + 2
            continue
        if char in ("'", '"'):
            quote = char
            index += 1
            while index < length:
                if sql_text[index] == quote:
                    if index + 1 < length and sql_text[index + 1] == quote:
                        index += 2
                        continue
                    index += 1
                    break
                if sql_text[index] == "\\" and quote == "'":
                    index += 2
                    continue
                index += 1
            continue
        if char == "$":
            match = re.match(r"\$[A-Za-z_][A-Za-z0-9_]*\$|\$\$", sql_text[index:])
            if match:
                tag = match.group(0)
                end = sql_text.find(tag, index + len(tag))
                index = length if end == -1 else end + len(tag)
                continue
        if char == ";":
            yield index
        index += 1


def validate_read_only_sql(sql_text: str) -> str:
    """Ensure a single read-only statement; raise AdapterError otherwise."""
    if not sql_text.strip():
        raise AdapterError("SQL statement is empty")

    semicolons = list(_semicolon_positions(sql_text))
    if semicolons:
        first = semicolons[0]
        rest_start = _skip_whitespace_and_comments(sql_text, first + 1)
        rest = sql_text[rest_start:]
        if rest.strip():
            raise AdapterError("Only a single SQL statement is allowed")

    statement = sql_text[: semicolons[0]] if semicolons else sql_text
    start = _skip_whitespace_and_comments(statement, 0)
    head = statement[start:].lstrip()
    if not head:
        raise AdapterError("SQL statement is empty")
    if not head.startswith("("):
        match = re.match(r"[A-Za-z]+", head)
        keyword = match.group(0).lower() if match else ""
        if keyword not in _READ_ONLY_KEYWORDS:
            raise AdapterError("Only read-only SELECT queries are allowed")
    return sql_text


@dataclass(frozen=True)
class PostgresAdapter:
    """Read-only PostgreSQL adapter backed by psycopg."""

    config: ConnectionConfig

    def _connect(self) -> psycopg.Connection[tuple[Any, ...]]:
        kwargs: dict[str, Any] = {
            "host": self.config.host,
            "port": self.config.port,
            "dbname": self.config.database,
            "user": self.config.username,
            "connect_timeout": _CONNECT_TIMEOUT,
            "application_name": "evil-connectors",
            "options": (
                f"-c default_transaction_read_only=on "
                f"-c statement_timeout={_STATEMENT_TIMEOUT_MS}"
            ),
        }
        if self.config.password is not None:
            kwargs["password"] = self.config.password
        if self.config.sslmode:
            kwargs["sslmode"] = self.config.sslmode
        return psycopg.connect(**kwargs)

    def test_connection(self) -> ConnectionTestResult:
        start = time.perf_counter()
        try:
            with self._connect() as conn:
                row = conn.execute("SELECT version()").fetchone()
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            version = str(row[0]) if row else None
            return ConnectionTestResult(
                ok=True,
                message="Connection successful",
                latency_ms=latency_ms,
                server_version=version,
            )
        except Exception as exc:
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            return ConnectionTestResult(
                ok=False,
                message=_error_message(exc),
                latency_ms=latency_ms,
            )

    def _read_all(
        self,
        query: sql.Composed | str,
        params: tuple[Any, ...] | None = None,
    ) -> list[tuple[Any, ...]]:
        try:
            with self._connect() as conn:
                cursor = conn.execute(query, params)
                return list(cursor.fetchall())
        except psycopg.Error as exc:
            raise AdapterError(_error_message(exc)) from exc

    def list_schemas(self) -> list[str]:
        rows = self._read_all(
            """
            SELECT schema_name
            FROM information_schema.schemata
            WHERE schema_name NOT LIKE 'pg\\_%%'
              AND schema_name <> 'information_schema'
            ORDER BY schema_name
            """
        )
        return [str(row[0]) for row in rows]

    def list_tables(self, schema: str) -> list[CatalogTable]:
        rows = self._read_all(
            """
            SELECT table_schema, table_name, table_type
            FROM information_schema.tables
            WHERE table_schema = %s
            ORDER BY table_name
            """,
            (schema,),
        )
        tables: list[CatalogTable] = []
        for schema_name, table_name, table_type in rows:
            kind = (
                "view"
                if table_type == "VIEW"
                else "table"
                if table_type == "BASE TABLE"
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
                EXISTS (
                    SELECT 1
                    FROM information_schema.table_constraints tc
                    JOIN information_schema.key_column_usage kcu
                      ON tc.constraint_name = kcu.constraint_name
                     AND tc.constraint_schema = kcu.constraint_schema
                    WHERE tc.table_schema = c.table_schema
                      AND tc.table_name = c.table_name
                      AND tc.constraint_type = 'PRIMARY KEY'
                      AND kcu.column_name = c.column_name
                ) AS is_primary_key
            FROM information_schema.columns c
            WHERE c.table_schema = %s AND c.table_name = %s
            ORDER BY c.ordinal_position
            """,
            (schema, table),
        )
        return [
            CatalogColumn(
                name=str(column_name),
                data_type=str(data_type),
                nullable=str(is_nullable).upper() == "YES",
                default=None if column_default is None else str(column_default),
                is_primary_key=bool(is_primary_key),
                ordinal_position=int(ordinal_position),
            )
            for (
                column_name,
                data_type,
                is_nullable,
                column_default,
                ordinal_position,
                is_primary_key,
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
        statement = sql.SQL("SELECT * FROM {}.{} LIMIT %s OFFSET %s").format(
            sql.Identifier(schema),
            sql.Identifier(table),
        )
        start = time.perf_counter()
        try:
            with self._connect() as conn:
                cursor = conn.execute(statement, (limit + 1, offset))
                rows = (
                    [
                        [_json_value(value) for value in row]
                        for row in cursor.fetchmany(limit + 1)
                    ]
                    if cursor.description
                    else []
                )
                columns = (
                    [col.name for col in cursor.description]
                    if cursor.description
                    else []
                )
        except psycopg.Error as exc:
            raise AdapterError(_error_message(exc)) from exc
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

    def execute_query(self, sql_text: str, *, max_rows: int) -> QueryResult:
        statement = validate_read_only_sql(sql_text)
        start = time.perf_counter()
        try:
            with self._connect() as conn:
                cursor = conn.execute(statement)
                if cursor.description:
                    columns = [col.name for col in cursor.description]
                    rows = [
                        [_json_value(value) for value in row]
                        for row in cursor.fetchmany(max_rows + 1)
                    ]
                else:
                    columns = []
                    rows = []
        except psycopg.Error as exc:
            raise AdapterError(_error_message(exc)) from exc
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
