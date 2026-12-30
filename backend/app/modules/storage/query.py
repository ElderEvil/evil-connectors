"""Stage authorized objects for one isolated DuckDB SELECT."""

import re
import time
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Timer

import duckdb
from evillab_kit import InvalidInput
from pydantic import TypeAdapter, ValidationError

from app.modules.connectors.adapters.base import ObjectStorageAdapter
from app.modules.connectors.adapters.sql import error_message, json_value
from app.modules.connectors.schemas import QueryResult
from app.modules.storage.schemas import Bucket, Key

MAX_FILES = 32
MAX_BYTES = 32 * 1024 * 1024
MAX_PAGES = 10
_SOURCE = TypeAdapter(tuple[Bucket, Key])
_READER = re.compile(
    rb"read_(csv|json|parquet)\s*\(\s*'s3://([^/']+)/((?:[^']|'')+)'\s*\)", re.I
)


def _sources(sql: str) -> tuple[str, dict[str, tuple[str, str]]]:
    # DuckDB token offsets are UTF-8 byte offsets. Only match a reader at a
    # token boundary, never inside a comment, string, or quoted identifier.
    raw = sql.encode()
    parts: list[bytes] = []
    sources: dict[str, tuple[str, str]] = {}
    end = 0
    for offset, _ in duckdb.tokenize(sql):
        match = _READER.match(raw, offset)
        if not match:
            continue
        fmt, bucket, key = (group.decode() for group in match.groups())
        try:
            source = _SOURCE.validate_python((bucket, key.replace("''", "'")))
        except ValidationError as exc:
            raise InvalidInput("Invalid S3 bucket or object key") from exc
        if not source[1].lower().endswith("." + fmt.lower()):
            raise InvalidInput("Match the reader to the object extension")
        if len(sources) >= MAX_FILES:
            raise InvalidInput("Use at most 32 storage readers")
        name = f"objects{len(sources)}"
        sources[name] = source
        parts.extend(
            [raw[end:offset], f"read_{fmt}(${name}, union_by_name=true)".encode()]
        )
        end = match.end()
    if not sources:
        raise InvalidInput(
            "Use read_csv, read_json or read_parquet with a literal s3://bucket/key"
        )
    return (b"".join(parts) + raw[end:]).decode(), sources


def _expand(storage: ObjectStorageAdapter, bucket: str, pattern: str) -> list[str]:
    prefix, star, suffix = pattern.partition("*")
    if not star:
        return [pattern]
    if "/" in suffix or "*" in suffix:
        raise InvalidInput("Use one * in the filename within a single folder")
    keys: list[str] = []
    token = None
    for _ in range(MAX_PAGES):
        page = storage.objects(bucket, prefix, token, 500)
        keys.extend(
            obj.key for obj in page.objects if obj.key[len(prefix) :].endswith(suffix)
        )
        if len(keys) > MAX_FILES:
            raise InvalidInput("Query at most 32 objects")
        token = page.next_token
        if not token:
            if not keys:
                raise InvalidInput("No objects matched this pattern")
            return keys
    raise InvalidInput("Narrow the prefix to at most 5,000 entries")


def _stage(
    storage: ObjectStorageAdapter, sources: dict[str, tuple[str, str]], root: Path
) -> dict[str, list[str]]:
    files: dict[tuple[str, str], str] = {}
    params: dict[str, list[str]] = {}
    remaining = MAX_BYTES
    for name, (bucket, pattern) in sources.items():
        paths = []
        for key in _expand(storage, bucket, pattern):
            if (bucket, key) not in files:
                if len(files) >= MAX_FILES:
                    raise InvalidInput("Query at most 32 objects")
                item = storage.details(bucket, key)
                if item.size > remaining:
                    raise InvalidInput("Query at most 32 MiB of objects")
                path = root / str(len(files))
                with path.open("wb") as output:
                    for chunk in storage.download(bucket, key, item.etag):
                        remaining -= len(chunk)
                        if remaining < 0:
                            raise InvalidInput("Query at most 32 MiB of objects")
                        output.write(chunk)
                files[bucket, key] = str(path)
            paths.append(files[bucket, key])
        params[name] = paths
    return params


def _check_select(db: duckdb.DuckDBPyConnection, sql: str) -> None:
    statements = db.extract_statements(sql)
    if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
        raise InvalidInput("Storage queries require one SELECT statement")


def query_objects(
    storage: ObjectStorageAdapter, sql: str, max_rows: int
) -> QueryResult:
    start = time.monotonic()
    config: dict[str, str | float | list[str]] = {
        "threads": 1,
        "memory_limit": "256MB",
        "max_temp_directory_size": "0B",
        "autoload_known_extensions": False,
        "autoinstall_known_extensions": False,
    }
    with (
        TemporaryDirectory() as directory,
        closing(duckdb.connect(config=config)) as db,
    ):
        try:
            _check_select(db, sql)
            statement, sources = _sources(sql)
            _check_select(db, statement)
            params = _stage(storage, sources, Path(directory))
            db.execute(
                "SET allowed_paths = ?",
                [[p for paths in params.values() for p in paths]],
            )
            db.execute("SET enable_external_access = false")
            db.execute("SET lock_configuration = true")
            timer = Timer(15, db.interrupt)
            timer.start()
            try:
                cursor = db.execute(statement, params)
                columns = [desc[0] for desc in cursor.description]
                rows = cursor.fetchmany(max_rows + 1)
            finally:
                timer.cancel()
                timer.join()
        except duckdb.InterruptException as exc:
            raise InvalidInput("DuckDB query exceeded 15 seconds") from exc
        except duckdb.Error as exc:
            raise InvalidInput(
                error_message(exc).replace(directory, "<storage>")
            ) from exc
    return QueryResult(
        columns=columns,
        rows=[[json_value(v) for v in row] for row in rows[:max_rows]],
        row_count=min(len(rows), max_rows),
        truncated=len(rows) > max_rows,
        duration_ms=round((time.monotonic() - start) * 1000, 2),
    )
