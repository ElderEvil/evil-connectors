from datetime import datetime
from decimal import Decimal
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest
from evillab_kit import InvalidInput

from app.modules.connectors.adapters import AdapterError
from app.modules.connectors.adapters.sql import json_value
from app.modules.connectors.errors import AccessDenied
from app.modules.connectors.models import Connector
from app.modules.connectors.repository import ConnectorRepository
from app.modules.connectors.schemas import QueryResult
from app.modules.connectors.service import ConnectorService
from app.modules.execution.comparison import (
    ComparisonRequest,
    ComparisonSource,
    compare_results,
)
from app.modules.execution.service import ExecutionService
from app.shared.principal import Principal


def result(*rows, columns=("id", "v"), truncated=False):
    return QueryResult(
        columns=list(columns),
        rows=json_value(rows),
        row_count=len(rows),
        duration_ms=1,
        truncated=truncated,
    )


def test_match_composite_keys_by_name_and_keep_partial_schema():
    left = result(
        [1, "a", None, 0],
        [1, "b", "", 1],
        [2, "a", "x", 0],
        columns=("id", "part", "v", "old"),
        truncated=True,
    )
    right = result(
        ["", "b", 1, 0],
        ["NULL", "a", 1, 1],
        ["x", "a", 3, 2],
        columns=("v", "part", "id", "new"),
    )
    diff = compare_results(left, right, ["id", "part"])
    assert diff.counts == {"Same": 1, "Only left": 1, "Only right": 1, "Changed": 1}
    assert diff.truncated == ["Left"]
    assert diff.left_only_columns == ["old"]
    assert diff.right_only_columns == ["new"]
    assert diff.rows[0].changed == [2, 3]
    assert diff.rows[0].values == ["1", '"a"', None, '"NULL"', "0", "1"]
    assert diff.rows[1].values[2:4] == ['""', '""']


@pytest.mark.parametrize(
    ("a", "b", "same"),
    [
        (None, "", False),
        ("", "NULL", False),
        (True, 1, False),
        ("1", 1, False),
        (Decimal("1.00"), 1, True),
        (Decimal("1.000000000000000001"), 1, False),
        (
            datetime.fromisoformat("2026-05-01T10:00+02:00"),
            datetime.fromisoformat("2026-05-01T08:00Z"),
            True,
        ),
        ({"x": 1, "y": [2, 3]}, {"y": [2, 3], "x": 1}, True),
        ([2, 3], [3, 2], False),
    ],
)
def test_types(a, b, same):
    diff = compare_results(result([1, a]), result([1, b]), ["id"])
    assert (diff.rows[0].status == "Same") is same


def test_large_keys_and_values_survive_wire():
    n = 2**53
    diff = compare_results(result([n, n], [n + 1, n]), result([n + 1, n + 1]), ["id"])
    assert diff.rows[1].values == [str(n + 1), str(n), str(n + 1)]
    assert diff.rows[1].status == "Changed"


@pytest.mark.parametrize(
    ("rows", "message"), [([[None, 1]], "NULL"), ([[1, 2], [1, 3]], "duplicate")]
)
def test_bad_key(rows, message):
    with pytest.raises(InvalidInput, match=f"Right.*{message}"):
        compare_results(result(), result(*rows), ["id"])


@pytest.mark.parametrize("denied", [0, 1, None])
def test_preflight_both_sources_before_execution(denied):
    actor = Principal(uuid4())
    repo = Mock(spec=ConnectorRepository)
    repo.grant.return_value = None
    connectors = [
        Connector(name="test", owner_id=uuid4() if i == denied else actor.user_id)
        for i in range(2)
    ]
    repo.get.side_effect = {c.id: c for c in connectors}.__getitem__
    service = ExecutionService(ConnectorService(repo, actor))
    request = ComparisonRequest(
        left=ComparisonSource(connector_id=connectors[0].id, sql="SELECT 1"),
        right=ComparisonSource(
            connector_id=connectors[1].id,
            sql="DELETE FROM t" if denied is None else "SELECT 1",
        ),
        keys=["id"],
    )
    with patch("app.modules.connectors.service.build_adapter") as build:
        with pytest.raises(AdapterError if denied is None else AccessDenied):
            service.compare(request)
        build.assert_not_called()


def test_comparison_executes_bounded_reads_with_driver_types(tmp_path):
    from app.modules.connectors.adapters.base import ConnectionConfig
    from app.modules.connectors.adapters.duckdb import DuckDBAdapter

    adapter = DuckDBAdapter(ConnectionConfig(path=str(tmp_path / "test.duckdb")))
    adapter.execute_statement("CREATE TABLE t AS SELECT range AS id FROM range(501)")
    connectors = Mock(spec=ConnectorService)
    connectors.principal = Principal(uuid4())
    connectors.repository = Mock()
    connectors.query_adapter_for.return_value = adapter
    request = ComparisonRequest(
        left=ComparisonSource(
            connector_id=uuid4(), sql="SELECT id, 1.00 AS amount FROM t ORDER BY id"
        ),
        right=ComparisonSource(connector_id=uuid4(), sql="SELECT 0 AS id, 1 AS amount"),
        keys=["id"],
    )
    diff = ExecutionService(connectors).compare(request)
    assert diff.truncated == ["Left"]
    assert diff.counts == {"Same": 1, "Only left": 499, "Only right": 0, "Changed": 0}
    assert diff.rows[0].values == ["0", "1.00", "1"]
