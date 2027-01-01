"""SQL statement validation and value serialization shared by source adapters."""

import re
import uuid
from collections.abc import Iterator
from datetime import date, datetime
from datetime import time as dt_time
from decimal import Decimal
from typing import Any

from app.modules.connectors.adapters.base import AdapterError, ReadWindow

_READ_ONLY_KEYWORDS = frozenset(
    {"select", "with", "table", "values", "show", "explain"}
)
_MAX_ERROR_LENGTH = 500


# Keep driver types distinguishable in memory without changing the JSON wire format.
class DecimalText(str):
    pass


class TimestampText(str):
    pass


def json_value(value: Any) -> Any:
    """Convert a driver value into something JSON-serializable."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Decimal):
        return DecimalText(value)
    if isinstance(value, datetime):
        return TimestampText(value.isoformat())
    if isinstance(value, (date, dt_time)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).hex()
    if isinstance(value, (list, tuple)):
        return [json_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): json_value(item) for key, item in value.items()}
    return str(value)


def error_message(exc: BaseException) -> str:
    """Normalize an exception into a concise user-facing message."""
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


def first_keyword(sql_text: str) -> str:
    """Return the first SQL keyword, skipping leading comments and whitespace."""
    start = _skip_whitespace_and_comments(sql_text, 0)
    match = re.match(r"[A-Za-z]+", sql_text[start:])
    return match.group(0).lower() if match else ""


def validate_single_statement(sql_text: str) -> str:
    """Reject empty SQL and multiple statements; return one trimmed statement."""
    if not sql_text.strip():
        raise AdapterError("SQL statement is empty")

    semicolons = list(_semicolon_positions(sql_text))
    if semicolons:
        first = semicolons[0]
        rest_start = _skip_whitespace_and_comments(sql_text, first + 1)
        if sql_text[rest_start:].strip():
            raise AdapterError("Only a single SQL statement is allowed")
        statement = sql_text[:first]
    else:
        statement = sql_text

    statement = statement.strip()
    if not statement:
        raise AdapterError("SQL statement is empty")
    return statement


def validate_read_only_sql(sql_text: str) -> str:
    """Ensure a single read-only statement; raise AdapterError otherwise."""
    statement = validate_single_statement(sql_text)
    start = _skip_whitespace_and_comments(statement, 0)
    head = statement[start:].lstrip()
    if not head.startswith("("):
        keyword = first_keyword(statement)
        if keyword not in _READ_ONLY_KEYWORDS:
            raise AdapterError("Only read-only SELECT queries are allowed")
    return statement


def insert_target(target: str, columns: list[str], *, mysql: bool = False) -> str:
    """Only portable identifiers enter SQL. Values are bound separately."""
    parts = target.split(".")
    if (
        not columns
        or len(parts) > 2
        or any(
            not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,62}", part)
            for part in [*parts, *columns]
        )
    ):
        raise AdapterError("Use simple table and column names of up to 63 characters")
    quote = "`" if mysql else '"'
    table = ".".join(quote + part + quote for part in parts)
    fields = ",".join(quote + part + quote for part in columns)
    return f"INSERT INTO {table} ({fields})"


def insert_sql(
    target: str, columns: list[str], marker: str, *, mysql: bool = False
) -> str:
    return (
        insert_target(target, columns, mysql=mysql)
        + " VALUES ("
        + ",".join([marker] * len(columns))
        + ")"
    )


def window_sql(
    sql: str, window: ReadWindow, marker: str = "?", *, backticks: bool = False
) -> str:
    """Wrap a validated read. Only the adapter supplies the parameter marker."""
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]{0,62}", window.column):
        raise AdapterError("Invalid watermark column")
    quote = "`" if backticks else '"'
    key = f"ec_source.{quote}{window.column}{quote}"
    predicate = ""
    if window.after is not None:
        if marker.startswith("%"):
            sql = sql.replace("%", "%%")
        predicate = f"WHERE {key} > {marker} OR {key} IS NULL"
    return f"SELECT * FROM (\n{sql}\n) AS ec_source {predicate} ORDER BY {key} ASC LIMIT {window.page_size + 1}"


def conflict_clause(columns: list[str], key: str | None) -> str:
    """Only call after insert_target has validated all selected column names."""
    if key is None:
        return ""
    if key not in columns or not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]{0,62}", key):
        raise AdapterError("Select the upsert key in the source query")
    assignments = ", ".join(
        f'"{col}" = excluded."{col}"' for col in columns if col != key
    )
    action = f"UPDATE SET {assignments}" if assignments else "NOTHING"
    return f' ON CONFLICT ("{key}") DO {action}'
