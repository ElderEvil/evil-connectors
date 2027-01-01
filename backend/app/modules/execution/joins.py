"""Join bounded result sets in a fresh DuckDB instance per request."""

import json
from contextlib import closing
from threading import Timer
from time import monotonic
from uuid import UUID

import duckdb
from evillab_kit import InvalidInput
from pydantic import BaseModel, Field

from app.modules.connectors.adapters.sql import (
    error_message,
    json_value,
    validate_read_only_sql,
)
from app.modules.connectors.schemas import QueryRequest, QueryResult


class Source(BaseModel):
    connector_id: UUID
    alias: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,47}$")
    sql: str = Field(min_length=1, max_length=100000)


class JoinRequest(QueryRequest):
    sources: list[Source] = Field(min_length=2, max_length=4)


def validate_join(request: JoinRequest) -> str:
    if len({s.alias.lower() for s in request.sources}) != len(request.sources):
        raise InvalidInput("Use a distinct alias for each source")
    return validate_read_only_sql(request.sql)


def check_snapshot(result: QueryResult, *, allow_partial: bool = False) -> None:
    if result.truncated and not allow_partial:
        raise InvalidInput(
            "Source exceeds 2,000 rows. Filter it before transferring data."
        )
    names = {name.casefold() for name in result.columns}
    if (
        not names
        or len(names) != len(result.columns)
        or any(not name or "\0" in name for name in names)
    ):
        raise InvalidInput("Give each source column a unique, nonempty name")
    if len(names) > 256 or len(result.model_dump_json().encode()) > 8 * 1024**2:
        raise InvalidInput("Each source is limited to 256 columns and 8 MiB")


def _stage(db: duckdb.DuckDBPyConnection, alias: str, result: QueryResult) -> None:
    expressions = []
    params = []
    for i, name in enumerate(result.columns):
        column = [row[i] for row in result.rows]
        if any(isinstance(v, (dict, list)) for v in column):
            column = [json.dumps(v) if v is not None else None for v in column]
        params.append(column)
        escaped = name.replace('"', '""')
        expressions.append(f'unnest(?) AS "{escaped}"')
    db.execute(
        f'CREATE TEMP TABLE "{alias}" AS SELECT ' + ",".join(expressions), params
    )


def join_results(
    sql: str, sources: dict[str, QueryResult], limit: int, started: float
) -> QueryResult:
    try:
        with closing(
            duckdb.connect(
                config={
                    "threads": 1,
                    "memory_limit": "256MB",
                    "max_temp_directory_size": "0B",
                    "enable_external_access": False,
                    "autoload_known_extensions": False,
                    "autoinstall_known_extensions": False,
                    "python_enable_replacements": False,
                }
            )
        ) as db:
            db.execute("SET lock_configuration=true")
            statements = db.extract_statements(sql)
            if (
                len(statements) != 1
                or statements[0].type != duckdb.StatementType.SELECT
            ):
                raise InvalidInput("Use one DuckDB SELECT to join the sources")
            timer = Timer(15, db.interrupt)
            timer.start()
            try:
                for alias, result in sources.items():
                    _stage(db, alias, result)
                cursor = db.execute(sql)
                columns = [desc[0] for desc in cursor.description]
                rows = cursor.fetchmany(limit + 1)
            finally:
                timer.cancel()
                timer.join()
    except duckdb.Error as exc:
        raise InvalidInput(error_message(exc)) from exc
    return QueryResult(
        columns=columns,
        rows=[[json_value(v) for v in row] for row in rows[:limit]],
        row_count=min(len(rows), limit),
        truncated=len(rows) > limit,
        duration_ms=round((monotonic() - started) * 1000, 2),
    )
