"""Bounded object previews. Object keys are never interpreted as file paths."""

import csv
import io
import json
import math
from contextlib import closing
from itertools import islice
from tempfile import NamedTemporaryFile
from typing import Any

import duckdb
from evillab_kit import InvalidInput

from app.modules.connectors.adapters.base import ObjectStorageAdapter
from app.modules.connectors.adapters.sql import json_value
from app.modules.storage.schemas import Preview

MAX_BYTES = 4 * 1024 * 1024
MAX_ROWS = 50
MAX_COLUMNS = 64


def _parquet(data: bytes) -> tuple[list[str], list[list[Any]]]:
    with (
        NamedTemporaryFile(suffix=".parquet") as file,
        closing(
            duckdb.connect(
                config={
                    "threads": 1,
                    "memory_limit": "96MB",
                    "max_temp_directory_size": "0B",
                    "autoload_known_extensions": False,
                    "autoinstall_known_extensions": False,
                }
            )
        ) as db,
    ):
        file.write(data)
        file.flush()
        db.execute("SET allowed_paths = ?", [[file.name]])
        db.execute("SET enable_external_access = false")
        table = db.read_parquet(file.name)
        if len(table.columns) > MAX_COLUMNS:
            raise InvalidInput("Preview supports up to 64 columns")
        return table.columns, [
            list(row) for row in table.limit(MAX_ROWS + 1).fetchall()
        ]


def _rows(ext: str, data: bytes) -> tuple[list[str], list[list[Any]]]:
    if ext == "parquet":
        return _parquet(data)
    text = data.decode("utf-8-sig")
    if ext == "csv":
        reader = csv.reader(io.StringIO(text), strict=True)
        headers = next(reader, [])
        rows = list(islice(reader, MAX_ROWS + 1))
        if any(len(r) != len(headers) for r in rows):
            raise InvalidInput("CSV rows do not match the header")
        return headers, rows
    value = json.loads(text)
    records = value[: MAX_ROWS + 1] if isinstance(value, list) else [value]
    if all(isinstance(r, dict) for r in records):
        columns = list(dict.fromkeys(k for r in records for k in r))
        if len(columns) > MAX_COLUMNS:
            raise InvalidInput("Preview supports up to 64 columns")
        return columns, [[r.get(k) for k in columns] for r in records]
    return ["Value"], [[r] for r in records]


def _cell(value: Any) -> Any:
    if isinstance(value, (dict, list, tuple)):
        value = json.dumps(value, default=str, ensure_ascii=False)
    elif isinstance(value, float) and not math.isfinite(value):
        value = str(value)
    value = json_value(value)
    if isinstance(value, str) and len(value) > 512:
        return value[:512] + "…"
    return value


def preview_object(storage: ObjectStorageAdapter, bucket: str, key: str) -> Preview:
    ext = key.rpartition(".")[2].lower()
    if ext not in {"csv", "json", "parquet"}:
        raise InvalidInput("Preview requires CSV, JSON or Parquet")
    item = storage.details(bucket, key)
    if item.size > MAX_BYTES:
        raise InvalidInput("Preview is limited to 4 MiB")
    data = bytearray()
    for chunk in storage.download(bucket, key, item.etag):
        if len(data) + len(chunk) > MAX_BYTES:
            raise InvalidInput("Preview is limited to 4 MiB")
        data.extend(chunk)
    try:
        headers, rows = _rows(ext, bytes(data))
        if len(headers) > MAX_COLUMNS:
            raise InvalidInput("Preview supports up to 64 columns")
        return Preview(
            columns=[h[:256] for h in headers],
            rows=[[_cell(v) for v in row] for row in rows[:MAX_ROWS]],
            truncated=len(rows) > MAX_ROWS,
        )
    except (csv.Error, ValueError, duckdb.Error, RecursionError, OverflowError) as exc:
        raise InvalidInput("Could not read this file as " + ext.upper()) from exc
