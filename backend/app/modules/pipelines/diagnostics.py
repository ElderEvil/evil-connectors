"""Inspect current metadata without replaying a transfer or running source SQL."""

from sqlglot import exp, parse_one
from sqlglot.errors import SqlglotError

from app.core.crypto import decrypt_secret
from app.modules.connectors.adapters.base import AdapterError, SQLAdapter
from app.modules.connectors.adapters.postgres import PostgresAdapter
from app.modules.connectors.adapters.sql import insert_target
from app.modules.connectors.schemas import ConnectorPublic
from app.modules.pipelines.models import Pipeline, PipelineRun
from app.modules.pipelines.schemas import DestinationCheck


def eligible(item: Pipeline, run: PipelineRun) -> bool:
    return (
        item.status == run.status == "failed"
        and item.last_run == run.started_at
        and run.phase == "writing destination"
        and not item.bucket
    )


def projection(sql: str, driver: str) -> dict[str, str | None]:
    """Infer explicit output names. Only simple literals get suggested types."""
    dialect = {"s3": "duckdb", "turso": "sqlite", "mariadb": "mysql"}.get(
        driver, driver
    )
    try:
        query = parse_one(sql, read=dialect)
    except SqlglotError, ValueError, RecursionError:
        return {}
    if not isinstance(query, exp.Select) or len(query.expressions) > 256:
        return {}
    fields: dict[str, str | None] = {}
    for node in query.expressions:
        if isinstance(node, exp.Alias):
            ident, value = node.args["alias"], node.this
        elif isinstance(node, exp.Column):
            ident, value = node.this, node
        else:
            return {}
        if not isinstance(ident, exp.Identifier) or value.is_star:
            return {}
        name = ident.name
        if driver == "postgres" and not ident.quoted:
            name = name.lower()
        if name in fields:
            return {}
        kind = None
        if isinstance(value, exp.Literal):
            if value.is_string:
                kind = "TEXT"
            elif value.is_int and len(value.name) <= 18:
                kind = "BIGINT"
        fields[name] = kind
    try:
        insert_target("target", list(fields))
    except AdapterError:
        return {}
    return fields


def draft_table(item: Pipeline, fields: dict[str, str | None]) -> str | None:
    if not fields or None in fields.values() or item.upsert_key:
        return None
    if len({name.lower() for name in fields}) != len(fields):
        return None
    # Use the same identifier validation as the writer before quoting names.
    insert_target(item.target, list(fields))
    target = ".".join(f'"{part}"' for part in item.target.split("."))
    definitions = ",\n  ".join(f'"{name}" {kind}' for name, kind in fields.items())
    return f"CREATE TABLE {target} (\n  {definitions}\n);"


def inspect_destination(
    item: Pipeline,
    source: ConnectorPublic,
    destination: ConnectorPublic,
    adapter: SQLAdapter,
) -> DestinationCheck:
    driver = destination.driver
    schema, _, table = item.target.rpartition(".")
    local = driver in ("sqlite", "turso", "duckdb")
    fields = (
        {}
        if item.stream
        else projection(decrypt_secret(item.sql_encrypted), source.driver)
    )
    try:
        if not schema:
            if isinstance(adapter, PostgresAdapter):
                schema = adapter.visible_schema(table) or ""
            else:
                schema = "main" if local else destination.database or ""
        if not schema or schema not in adapter.list_schemas():
            return DestinationCheck(status="not_visible")

        def normalize(name: str) -> str:
            return name.lower() if local else name

        match = next(
            (
                t
                for t in adapter.list_tables(schema)
                if normalize(t.name) == normalize(table)
            ),
            None,
        )
        if not match:
            if local and schema == "main" and not table.lower().startswith("sqlite_"):
                return DestinationCheck(
                    status="missing", draft=draft_table(item, fields)
                )
            return DestinationCheck(status="not_visible")
        if not fields:
            return DestinationCheck(status="present")

        def column_name(name: str) -> str:
            return name.lower() if driver in ("mysql", "mariadb") else normalize(name)

        names = {column_name(c.name) for c in adapter.list_columns(schema, match.name)}
        if not names:
            return DestinationCheck(status="present")
        missing = [name for name in fields if column_name(name) not in names]
        if missing:
            return DestinationCheck(status="missing_columns", missing_columns=missing)
        return DestinationCheck(status="matched")
    except AdapterError:
        return DestinationCheck(status="unavailable")
