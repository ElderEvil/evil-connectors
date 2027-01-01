"""Compare bounded query results before sending exact display values to the browser."""

import json
from collections import Counter
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from evillab_kit import InvalidInput
from pydantic import BaseModel, Field

from app.modules.connectors.adapters.sql import DecimalText, TimestampText
from app.modules.connectors.schemas import QueryResult
from app.modules.execution.joins import check_snapshot


class ComparisonSource(BaseModel):
    connector_id: UUID
    sql: str = Field(min_length=1, max_length=100_000)


class ComparisonRequest(BaseModel):
    left: ComparisonSource
    right: ComparisonSource
    keys: list[str] = Field(min_length=1, max_length=256)


type Status = Literal["Only left", "Only right", "Changed", "Same"]


class ComparisonRow(BaseModel):
    status: Status
    values: list[str | None]
    changed: list[int]


class ComparisonResult(BaseModel):
    columns: list[str]
    rows: list[ComparisonRow]
    counts: dict[str, int]
    left_only_columns: list[str]
    right_only_columns: list[str]
    truncated: list[str]


def _canonical(value: Any) -> Any:
    if isinstance(value, TimestampText):
        return datetime.fromisoformat(value)
    if isinstance(value, (int, float, DecimalText)) and not isinstance(value, bool):
        number = Decimal(str(value))
        if not number.is_finite():
            raise InvalidInput("Cast non-finite numbers to text before comparing.")
        return number
    if isinstance(value, dict):
        return ("object", frozenset((k, _canonical(v)) for k, v in value.items()))
    if isinstance(value, list):
        return ("array", tuple(map(_canonical, value)))
    return (type(value), value)


def _display(value: Any) -> str | None:
    if value is None or isinstance(value, (DecimalText, TimestampText)):
        return value
    return json.dumps(value, ensure_ascii=False)


def _index(
    result: QueryResult, keys: list[str], side: str
) -> dict[tuple[Any, ...], dict[str, Any]]:
    check_snapshot(result, allow_partial=True)
    if not set(keys).issubset(result.columns):
        raise InvalidInput(
            f"{side} result is missing a key column. Check names and case."
        )
    index = {}
    for values in result.rows:
        row = dict(zip(result.columns, values, strict=True))
        if any(row[k] is None for k in keys):
            raise InvalidInput(
                f"{side} result contains a NULL key. Choose non-null columns."
            )
        key = tuple(_canonical(row[k]) for k in keys)
        if key in index:
            raise InvalidInput(
                f"{side} result contains a duplicate key. Add another key column."
            )
        index[key] = row
    return index


def compare_results(
    left: QueryResult, right: QueryResult, keys: list[str]
) -> ComparisonResult:
    if len(set(keys)) != len(keys):
        raise InvalidInput("Choose distinct key columns.")
    a = _index(left, keys, "Left")
    b = _index(right, keys, "Right")
    left_only = [c for c in left.columns if c not in right.columns]
    right_only = [c for c in right.columns if c not in left.columns]
    common = [c for c in left.columns if c in right.columns and c not in keys]
    columns = [
        *keys,
        *(f"{c} · {side}" for c in common for side in ("L", "R")),
        *(f"{c} · L" for c in left_only),
        *(f"{c} · R" for c in right_only),
    ]
    rows = []
    for key in dict.fromkeys([*a, *b]):
        lrow, rrow = a.get(key, {}), b.get(key, {})
        values = [_display((lrow or rrow)[k]) for k in keys]
        changed = []
        for name in common:
            if lrow and rrow and _canonical(lrow[name]) != _canonical(rrow[name]):
                changed.extend((len(values), len(values) + 1))
            values.extend(_display(row[name]) if row else "—" for row in (lrow, rrow))
        for row, extra in ((lrow, left_only), (rrow, right_only)):
            values.extend(_display(row[c]) if row else "—" for c in extra)
        status: Status = (
            "Only right"
            if not lrow
            else "Only left"
            if not rrow
            else "Changed"
            if changed
            else "Same"
        )
        rows.append(ComparisonRow(status=status, values=values, changed=changed))
    counts = Counter(row.status for row in rows)
    return ComparisonResult(
        columns=columns,
        rows=rows,
        counts={s: counts[s] for s in ("Only left", "Only right", "Changed", "Same")},
        left_only_columns=left_only,
        right_only_columns=right_only,
        truncated=[
            side
            for side, result in (("Left", left), ("Right", right))
            if result.truncated
        ],
    )
