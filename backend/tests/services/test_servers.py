import os
from unittest.mock import MagicMock, patch

import pytest

from app.modules.connectors.adapters import (
    AdapterError,
    ConnectionConfig,
    SQLAdapter,
    build_adapter,
)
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


@pytest.mark.parametrize("driver,port", [("mysql", 53306), ("mariadb", 53307)])
def test_live_server(driver: str, port: int) -> None:
    password = os.getenv("EC_TEST_MYSQL_PASSWORD")
    if not password:
        pytest.skip("Requires disposable database servers")
    adapter = build_adapter(
        ConnectorDriver(driver),
        ConnectionConfig(
            host="127.0.0.1",
            port=port,
            database="warehouse",
            username="root",
            password=password,
        ),
    )
    assert isinstance(adapter, SQLAdapter)
    result = adapter.test_connection()
    assert result.ok, result.message
    assert "warehouse" in adapter.list_schemas()
    adapter.execute_statement("CREATE TABLE ec_check (id INT PRIMARY KEY)")
    try:
        adapter.execute_statement("INSERT INTO ec_check VALUES (1),(2)")
        assert "ec_check" in [t.name for t in adapter.list_tables("warehouse")]
        assert adapter.list_columns("warehouse", "ec_check")[0].is_primary_key
        assert adapter.fetch_rows("warehouse", "ec_check", limit=1, offset=0).truncated
        assert adapter.execute_query(
            "SELECT count(*) FROM ec_check", max_rows=2
        ).rows == [[2]]
    finally:
        adapter.execute_statement("DROP TABLE ec_check")
