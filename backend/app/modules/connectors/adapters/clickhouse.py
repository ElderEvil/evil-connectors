"""ClickHouse HTTP interface. Credentials stay in headers on the configured origin."""

import json
from time import perf_counter

import httpx
from evillab_kit.http import FetchError, ResponseTooLarge, bounded_fetch

from app.modules.connectors.adapters.base import AdapterError
from app.modules.connectors.adapters.server import ServerAdapter
from app.modules.connectors.adapters.sql import first_keyword, insert_target
from app.modules.connectors.schemas import ForeignKey, QueryResult, StatementResult

FETCH_TIMEOUT = 20


class ClickHouseAdapter(ServerAdapter):
    watermark_marker = "{ec_mark:Int64}"
    schemas_sql = """SELECT name FROM system.databases WHERE lower(name) NOT IN ('information_schema','system')
      ORDER BY name=currentDatabase() DESC,name"""
    tables_sql = """SELECT name,if(endsWith(engine,'View'),'view','table')
      FROM system.tables WHERE database={db:String} ORDER BY name"""
    columns_sql = """WITH (SELECT splitByString(', ', primary_key) FROM system.tables
        WHERE database={db:String} AND name={tbl:String}) AS keys
      SELECT name,type,startsWith(type,'Nullable('),nullIf(default_expression,''),
        is_in_primary_key,position,greatest(indexOf(keys,name),indexOf(keys,concat('`',name,'`')))
      FROM system.columns WHERE database={db:String} AND table={tbl:String} ORDER BY position"""

    def run(
        self,
        statement: str,
        limit: int,
        params: dict[str, str | int] | None = None,
        *,
        write: bool = False,
    ) -> StatementResult:
        start = perf_counter()
        c = self.config
        tls = c.sslmode == "verify-full"
        options = {
            "database": c.database or "default",
            "default_format": "JSONCompact",
            "max_execution_time": "15",
            "max_result_rows": str(limit + 1),
            "result_overflow_mode": "break",
            "wait_end_of_query": "1",
            "output_format_json_quote_64bit_integers": "0",
        }
        if not write:
            options["readonly"] = "1"
        for key, value in (params or {}).items():
            options["param_" + key] = str(value)
        try:
            url = httpx.URL(
                scheme="https" if tls else "http",
                host=c.host or "",
                port=c.port or (8443 if tls else 8123),
                path="/",
            )
            body = bounded_fetch(
                "POST",
                url,
                params=options,
                headers={
                    "X-ClickHouse-User": c.username or "default",
                    "X-ClickHouse-Key": c.password or "",
                },
                content=statement.encode(),
                timeout=FETCH_TIMEOUT,
                max_bytes=16 * 1024 * 1024,
            )
            data = json.loads(body) if body.strip() else {"meta": [], "data": []}
            columns = [field["name"] for field in data["meta"]]
            rows = data["data"]
            if not isinstance(rows, list) or any(
                not isinstance(row, list) or len(row) != len(columns) for row in rows
            ):
                raise ValueError
        except ResponseTooLarge:
            raise AdapterError(
                "Result exceeds 16 MiB. Select fewer or smaller rows."
            ) from None
        except (
            FetchError,
            httpx.InvalidURL,
            ValueError,
            KeyError,
            TypeError,
        ) as exc:
            raise AdapterError(
                "ClickHouse request failed. Check connection, permissions and SQL. Omit FORMAT clauses."
            ) from exc
        return StatementResult(
            command=first_keyword(statement).upper(),
            columns=columns,
            rows=rows[:limit],
            row_count=min(limit, len(rows)),
            truncated=len(rows) > limit,
            duration_ms=(perf_counter() - start) * 1000,
        )

    def append_rows(
        self, target: str, data: QueryResult, *, upsert_key: str | None = None
    ) -> None:
        if upsert_key is not None:
            raise AdapterError("This destination does not support targeted upserts")
        statement = (
            insert_target(target, data.columns, mysql=True)
            + " FORMAT JSONCompactEachRow\n"
        )
        self.run(
            statement
            + "\n".join(json.dumps(row, allow_nan=False) for row in data.rows),
            500,
            write=True,
        )

    def foreign_keys(self, schema: str) -> list[ForeignKey]:
        return []
