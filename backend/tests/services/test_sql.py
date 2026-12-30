from datetime import UTC, date, datetime, time
from decimal import Decimal
from uuid import uuid4

import pytest

from app.modules.connectors.adapters import AdapterError
from app.modules.connectors.adapters.sql import (
    error_message,
    json_value,
    validate_read_only_sql,
    validate_single_statement,
)


def test_nested_driver_values_preserve_precision_and_types() -> None:
    key = uuid4()
    amount = Decimal("1234567890.012345678900")
    row = {
        key: (
            amount,
            date(2026, 12, 30),
            time(9, 5),
            datetime(2026, 12, 30, tzinfo=UTC),
        ),
        "data": [memoryview(b"\x00\xff"), bytearray(b"abc"), key, None],
    }
    assert json_value(row) == {
        str(key): [
            "1234567890.012345678900",
            "2026-12-30",
            "09:05:00",
            "2026-12-30T00:00:00+00:00",
        ],
        "data": ["00ff", "616263", str(key), None],
    }


@pytest.mark.parametrize(
    "query",
    [
        "/* header ; */ SELECT 'it''s; fine' AS \"a;b\"",
        "-- header ;\nSELECT $$a;b$$, $body$x;y$body$",
        r"SELECT E'it\'s; fine'",
    ],
)
def test_single_statement_with_embedded_semicolons(query: str) -> None:
    assert validate_read_only_sql(query + "; /* done */ -- end") == query
    with pytest.raises(AdapterError, match="single"):
        validate_single_statement(query + "; /* more */ SELECT 2")


@pytest.mark.parametrize("query", [" ", ";", " ; -- done"])
def test_empty_statement(query: str) -> None:
    with pytest.raises(AdapterError, match="empty"):
        validate_single_statement(query)


def test_driver_error_is_one_bounded_line() -> None:
    message = error_message(ValueError("line one\n  line two " + "x" * 600))
    assert message.startswith("line one line two ")
    assert len(message) == 500 and message.endswith("…")
