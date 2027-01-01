"""PostgreSQL source adapter.

Read operations use read-only connections (`default_transaction_read_only=on`)
with a bounded `statement_timeout`. Console writes are explicit and only
allowed through `execute_statement`, always limited to a single statement.
"""

import time
from dataclasses import dataclass
from typing import Any, LiteralString

import psycopg
from psycopg import sql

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

_CONNECT_TIMEOUT = 5
_STATEMENT_TIMEOUT_MS = 15_000


def bound_identifier(*parts: str) -> sql.Identifier:
    # psycopg processes % placeholders even inside quoted names when binding.
    return sql.Identifier(*(part.replace("%", "%%") for part in parts))


def primary_order(conn: psycopg.Connection, schema: str, table: str) -> sql.Composable:
    keys = conn.execute(
        """
        SELECT a.attname FROM pg_catalog.pg_constraint p
        JOIN pg_catalog.pg_class t ON t.oid=p.conrelid
        JOIN pg_catalog.pg_namespace n ON n.oid=t.relnamespace
        CROSS JOIN unnest(p.conkey) WITH ORDINALITY AS k(num,pos)
        JOIN pg_catalog.pg_attribute a ON a.attrelid=t.oid AND a.attnum=k.num
        WHERE n.nspname=%s AND t.relname=%s AND p.contype='p' ORDER BY k.pos
        """,
        (schema, table),
    ).fetchall()
    if not keys:
        return sql.SQL("")
    return sql.SQL("ORDER BY ") + sql.SQL(", ").join(
        bound_identifier("src", name) for (name,) in keys
    )


@dataclass(frozen=True)
class PostgresAdapter:
    """PostgreSQL adapter backed by psycopg."""

    config: ConnectionConfig

    def _connect(
        self, *, read_only: bool = True
    ) -> psycopg.Connection[tuple[Any, ...]]:
        host = self.config.host
        database = self.config.database
        username = self.config.username
        if not host or not database or not username:
            raise AdapterError(
                "PostgreSQL connection requires host, database and username"
            )
        options = f"-c statement_timeout={_STATEMENT_TIMEOUT_MS}"
        if read_only:
            options = f"-c default_transaction_read_only=on {options}"
        kwargs: dict[str, Any] = {
            "host": host,
            "port": self.config.port or 5432,
            "dbname": database,
            "user": username,
            "connect_timeout": _CONNECT_TIMEOUT,
            "application_name": "evil-connectors",
            "options": options,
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
                message=error_message(exc),
                latency_ms=latency_ms,
            )

    def _read_all(
        self,
        query: sql.Composed | LiteralString,
        params: tuple[Any, ...] | None = None,
    ) -> list[tuple[Any, ...]]:
        try:
            with self._connect() as conn:
                cursor = conn.execute(query, params)
                return list(cursor.fetchall())
        except psycopg.Error as exc:
            raise AdapterError(error_message(exc)) from exc

    def visible_schema(self, table: str) -> str | None:
        """Resolve an unqualified, quoted target through the actual search path."""
        rows = self._read_all(
            "SELECT n.nspname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE c.relname = %s AND pg_table_is_visible(c.oid)",
            (table,),
        )
        return str(rows[0][0]) if rows else None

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
        start = time.perf_counter()
        try:
            with self._connect() as conn:
                statement = sql.SQL(
                    "SELECT * FROM {} AS src {} LIMIT %s OFFSET %s"
                ).format(
                    bound_identifier(schema, table), primary_order(conn, schema, table)
                )
                cursor = conn.execute(statement, (limit + 1, offset))
                rows = (
                    [
                        [json_value(value) for value in row]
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
            statement = window_sql(statement, window, "%s")
            params = window.params
        start = time.perf_counter()
        try:
            with self._connect() as conn:
                cursor = conn.execute(
                    statement.encode(conn.info.encoding), params or None, prepare=True
                )
                if cursor.description:
                    columns = [col.name for col in cursor.description]
                    rows = [
                        [json_value(value) for value in row]
                        for row in cursor.fetchmany(max_rows + 1)
                    ]
                else:
                    columns = []
                    rows = []
        except psycopg.Error as exc:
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
            with self._connect(read_only=False) as conn:
                cursor = conn.execute(
                    statement.encode(conn.info.encoding), prepare=True
                )
                if cursor.description:
                    columns = [col.name for col in cursor.description]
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
        except psycopg.Error as exc:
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
        with self._connect(read_only=False) as conn:
            conn.cursor().executemany(
                (
                    insert_sql(target, data.columns, "%s")
                    + conflict_clause(data.columns, upsert_key)
                ).encode(),
                data.rows,
            )

    def foreign_keys(self, schema: str) -> list[ForeignKey]:
        return relationships(
            self._read_all(
                """
        SELECT fk.conname,child.relname,src.attname,parent_ns.nspname,parent.relname,dst.attname
        FROM pg_constraint fk
        JOIN pg_class child ON child.oid=fk.conrelid
        JOIN pg_namespace child_ns ON child_ns.oid=child.relnamespace
        JOIN pg_class parent ON parent.oid=fk.confrelid
        JOIN pg_namespace parent_ns ON parent_ns.oid=parent.relnamespace
        CROSS JOIN LATERAL unnest(fk.conkey,fk.confkey) WITH ORDINALITY AS pair(src,dst,pos)
        JOIN pg_attribute src ON src.attrelid=child.oid AND src.attnum=pair.src
        JOIN pg_attribute dst ON dst.attrelid=parent.oid AND dst.attnum=pair.dst
        WHERE fk.contype='f' AND child_ns.nspname=%s
          AND has_table_privilege(child.oid,'SELECT') AND has_table_privilege(parent.oid,'SELECT')
        ORDER BY child.relname,fk.conname,pair.pos
        """,
                (schema,),
            )
        )
