import os
from unittest.mock import MagicMock, patch

import httpx
import pytest

from app.modules.connectors.adapters import (
    AdapterError,
    ConnectionConfig,
    SQLAdapter,
    build_adapter,
)
from app.modules.connectors.adapters.base import ReadWindow
from app.modules.connectors.models import ConnectorDriver


@pytest.mark.parametrize("driver", ["mysql", "mariadb"])
def test_mysql_protocol(driver: str) -> None:
    adapter = build_adapter(
        ConnectorDriver(driver), ConnectionConfig(host="localhost", port=3306)
    )
    assert isinstance(adapter, SQLAdapter)
    conn = MagicMock()
    conn.get_server_info.return_value = driver
    cursor = conn.cursor.return_value
    cursor.description = [("value",)]
    cursor.fetchmany.return_value = [(1,), (2,)]
    with patch("pymysql.connect") as connect:
        connect.return_value.__enter__.return_value = conn
        result = adapter.execute_query("SELECT 1", max_rows=1)
        assert result.rows == [[1]] and result.truncated
        cursor.execute.assert_any_call("START TRANSACTION READ ONLY")
        conn.commit.assert_not_called()
        for sql in [
            "DELETE FROM t",
            "SELECT 1; DROP TABLE t",
            "SELECT 1 INTO OUTFILE 'x'",
            "/*! DELETE FROM t */ SELECT 1",
        ]:
            with pytest.raises(AdapterError):
                adapter.execute_query(sql, max_rows=1)
        cursor.description = None
        cursor.rowcount = 1
        assert adapter.execute_statement("INSERT INTO t VALUES (1)").affected_rows == 1
        conn.commit.assert_called_once()
        connect.side_effect = OSError("secret")
        result_test = adapter.test_connection()
        assert not result_test.ok and "secret" not in result_test.message


@pytest.mark.parametrize(
    "driver,port", [("mysql", 53306), ("mariadb", 53307), ("clickhouse", 58123)]
)
def test_live_server(driver: str, port: int) -> None:
    ch = driver == "clickhouse"
    password = os.getenv("EC_TEST_CH_PASSWORD" if ch else "EC_TEST_MYSQL_PASSWORD")
    if not password:
        pytest.skip("Requires disposable database servers")
    adapter = build_adapter(
        ConnectorDriver(driver),
        ConnectionConfig(
            host="127.0.0.1",
            port=port,
            database="warehouse",
            username="analyst" if ch else "root",
            password=password,
        ),
    )
    assert isinstance(adapter, SQLAdapter)
    result = adapter.test_connection()
    assert result.ok, result.message
    assert "warehouse" in adapter.list_schemas()
    adapter.execute_statement(
        "CREATE TABLE ec_check (id Int32) ENGINE=MergeTree ORDER BY id"
        if ch
        else "CREATE TABLE ec_check (id INT PRIMARY KEY)"
    )
    try:
        if not ch:
            adapter.execute_statement(
                "CREATE TABLE ec_child (parent_id INT, FOREIGN KEY(parent_id) REFERENCES ec_check(id))"
            )
            try:
                assert adapter.foreign_keys("warehouse")[0].columns == ["parent_id"]
            finally:
                adapter.execute_statement("DROP TABLE ec_child")
        else:
            assert adapter.foreign_keys("warehouse") == []
        adapter.execute_statement("INSERT INTO ec_check VALUES (1),(2)")
        assert "ec_check" in [t.name for t in adapter.list_tables("warehouse")]
        assert adapter.list_columns("warehouse", "ec_check")[0].is_primary_key
        adapter.append_rows(
            "ec_check", adapter.execute_query("SELECT 3 AS id", max_rows=1)
        )
        assert adapter.execute_query(
            "SELECT id FROM ec_check", max_rows=5, window=ReadWindow("id", 1)
        ).rows == [[2], [3]]
        assert adapter.fetch_rows("warehouse", "ec_check", limit=1, offset=0).truncated
        assert adapter.execute_query(
            "SELECT count(*) FROM ec_check", max_rows=2
        ).rows == [[3]]
    finally:
        adapter.execute_statement("DROP TABLE ec_check")


def test_clickhouse_http() -> None:
    adapter = build_adapter(
        ConnectorDriver.CLICKHOUSE,
        ConnectionConfig(
            host="warehouse.local", port=8443, sslmode="verify-full", password="secret"
        ),
    )
    assert isinstance(adapter, SQLAdapter)
    with patch("httpx.AsyncHTTPTransport.handle_async_request") as send:
        send.return_value = httpx.Response(
            200, stream=httpx.ByteStream(b'{"meta":[{"name":"x"}],"data":[[1],[2]]}')
        )
        result = adapter.execute_query("SELECT 1", max_rows=1)
        assert result.truncated and result.rows == [[1]]
        request = send.call_args.args[0]
        assert str(request.url.copy_with(query=None)) == "https://warehouse.local:8443/"
        assert request.url.params["readonly"] == "1"
        assert request.headers["X-ClickHouse-Key"] == "secret"
        assert "secret" not in str(request.url)
        send.return_value = httpx.Response(200, stream=httpx.ByteStream(b""))
        adapter.execute_statement("CREATE TABLE t (id Int32) ENGINE=Memory")
        assert "readonly" not in send.call_args.args[0].url.params
        send.return_value = httpx.Response(
            302, headers={"location": "https://other.example"}
        )
        assert not adapter.test_connection().ok and send.call_count == 3
        send.return_value = httpx.Response(
            200, stream=httpx.ByteStream(b"invalid secret")
        )
        failure = adapter.test_connection()
        assert not failure.ok and "secret" not in failure.message
        send.return_value = httpx.Response(
            200, headers={"Content-Length": str(16 * 1024 * 1024 + 1)}
        )
        with pytest.raises(AdapterError, match="Result exceeds 16 MiB"):
            adapter.execute_query("SELECT 1", max_rows=1)
