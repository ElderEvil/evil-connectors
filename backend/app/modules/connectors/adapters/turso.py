"""Remote libSQL over Turso's stateless SQL HTTP API."""

import json
from dataclasses import dataclass
from time import perf_counter
from typing import Any

import httpx

from app.modules.connectors.adapters.base import (
    AdapterError,
    ConnectionConfig,
    ReadWindow,
)
from app.modules.connectors.adapters.sql import (
    conflict_clause,
    first_keyword,
    insert_target,
    validate_read_only_sql,
    validate_single_statement,
    window_sql,
)
from app.modules.connectors.adapters.sqlite import SQLiteCatalog, _quote_identifier
from app.modules.connectors.schemas import (
    ConnectionTestResult,
    QueryResult,
    StatementResult,
    TableRowsResult,
)

MAX_RESPONSE = 16 * 1024 * 1024


def _bind(value: Any) -> dict[str, Any]:
    if value is None:
        return {"type": "null"}
    if isinstance(value, int):
        return {"type": "integer", "value": str(int(value))}
    if isinstance(value, float):
        return {"type": "float", "value": value}
    if isinstance(value, str):
        return {"type": "text", "value": value}
    raise AdapterError("Turso transfers require scalar values")


def _value(cell: dict[str, Any]) -> Any:
    match cell["type"]:
        case "integer":
            return int(cell["value"])
        case "null":
            return None
        case "blob":
            return "base64:" + cell["base64"]
        case "text" | "float":
            return cell["value"]
        case _:
            raise AdapterError("Unsupported Turso result type")


@dataclass(frozen=True)
class TursoAdapter(SQLiteCatalog):
    config: ConnectionConfig

    def _execute(self, sql: str, args: list[Any] | None = None) -> dict[str, Any]:
        endpoint = self.config.endpoint or ""
        if endpoint.lower().startswith("libsql://"):
            endpoint = "https://" + endpoint[9:]
        stmt = {"sql": sql, "args": [_bind(v) for v in args or []]}
        body = {"requests": [{"type": "execute", "stmt": stmt}, {"type": "close"}]}
        try:
            with httpx.stream(
                "POST",
                endpoint + "/v2/pipeline",
                headers={"Authorization": f"Bearer {self.config.password}"},
                json=body,
                timeout=15,
                follow_redirects=False,
                trust_env=False,
            ) as response:
                if response.status_code in (401, 403):
                    raise AdapterError(
                        "Turso denied access. Check the database token and permissions."
                    )
                response.raise_for_status()
                raw = bytearray()
                for chunk in response.iter_bytes(65536):
                    raw.extend(chunk)
                    if len(raw) > MAX_RESPONSE:
                        raise AdapterError(
                            "Turso response exceeds 16 MiB. Narrow the query."
                        )
            result = json.loads(raw)["results"][0]
            if result["type"] != "ok":
                raise AdapterError(
                    "Turso rejected the statement. Check the SQL and token permissions."
                )
            data = result["response"]["result"]
            return {
                "columns": [col["name"] for col in data["cols"]],
                "rows": [[_value(cell) for cell in row] for row in data["rows"]],
                "affected_rows": int(data["affected_row_count"]),
            }
        except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError) as exc:
            raise AdapterError(
                "Turso request failed. Check the database URL and server availability."
            ) from exc

    def test_connection(self) -> ConnectionTestResult:
        try:
            result = self.execute_query("SELECT sqlite_version()", max_rows=1)
            return ConnectionTestResult(
                ok=True,
                message="Connected",
                latency_ms=result.duration_ms,
                server_version=str(result.rows[0][0])
                if result.rows and result.columns
                else None,
            )
        except AdapterError as exc:
            return ConnectionTestResult(ok=False, message=str(exc))

    def _read_all(self, query: str) -> list[tuple[Any, ...]]:
        return [tuple(row) for row in self._execute(query)["rows"]]

    def _query(
        self, sql: str, limit: int, args: list[Any] | None = None
    ) -> QueryResult:
        start = perf_counter()
        data = self._execute(sql, args)
        rows = data["rows"]
        return QueryResult(
            columns=data["columns"],
            rows=rows[:limit],
            row_count=min(len(rows), limit),
            truncated=len(rows) > limit,
            duration_ms=(perf_counter() - start) * 1000,
        )

    def execute_query(
        self, sql_text: str, *, max_rows: int, window: ReadWindow | None = None
    ) -> QueryResult:
        sql = validate_read_only_sql(sql_text)
        if window:
            return self._query(window_sql(sql, window), max_rows, list(window.params))
        # libSQL does not allow PRAGMA query_only. A SELECT subquery also
        # excludes data-changing WITH statements and bounds rows at the server.
        return self._query(f"SELECT * FROM (\n{sql}\n) LIMIT {max_rows + 1}", max_rows)

    def fetch_rows(
        self, schema: str, table: str, *, limit: int, offset: int
    ) -> TableRowsResult:
        name = f"{_quote_identifier(schema)}.{_quote_identifier(table)}"
        result = self._query(
            f"SELECT * FROM {name} LIMIT {limit + 1} OFFSET {offset}", limit
        )
        return TableRowsResult(**result.model_dump(), limit=limit, offset=offset)

    def execute_statement(
        self, sql_text: str, *, max_rows: int = 500
    ) -> StatementResult:
        sql = validate_single_statement(sql_text)
        start = perf_counter()
        data = self._execute(sql)
        rows = data.pop("rows")
        return StatementResult(
            **data,
            command=first_keyword(sql).upper() or "SQL",
            rows=rows[:max_rows],
            row_count=min(len(rows), max_rows),
            truncated=len(rows) > max_rows,
            duration_ms=(perf_counter() - start) * 1000,
        )

    def append_rows(
        self, target: str, data: QueryResult, *, upsert_key: str | None = None
    ) -> None:
        prefix = insert_target(target, data.columns)
        if not data.rows:
            return
        if len(data.rows) * len(data.columns) > 32766:
            raise AdapterError(
                "Reduce the Turso transfer to 32,766 bound values or fewer"
            )
        markers = "(" + ",".join("?" for _ in data.columns) + ")"
        self._execute(
            prefix
            + " VALUES "
            + ",".join([markers] * len(data.rows))
            + conflict_clause(data.columns, upsert_key),
            [v for row in data.rows for v in row],
        )
