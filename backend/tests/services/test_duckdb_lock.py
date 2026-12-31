import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest
from filelock import Timeout

from app.modules.connectors.adapters.base import AdapterError, ConnectionConfig
from app.modules.connectors.adapters.duckdb import DuckDBAdapter


def test_worker_waits_for_another_process(tmp_path):
    path = str(tmp_path / "shared.duckdb")
    db = DuckDBAdapter(ConnectionConfig(path=path))
    db.execute_statement("CREATE TABLE records(id int)")
    # Keep a real write connection open while a second adapter reads.
    writer = """
import sys
from app.modules.connectors.adapters.base import ConnectionConfig
from app.modules.connectors.adapters.duckdb import DuckDBAdapter
with DuckDBAdapter(ConnectionConfig(path=sys.argv[1]))._connect() as conn:
    conn.execute("INSERT INTO records VALUES (42)")
    print("ready", flush=True)
    sys.stdin.readline()
"""
    with (
        subprocess.Popen(
            [sys.executable, "-c", writer, path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        ) as child,
        ThreadPoolExecutor(max_workers=1) as pool,
    ):
        assert child.stdin and child.stdout
        try:
            assert child.stdout.readline().strip() == "ready"
            read = pool.submit(db.execute_query, "SELECT * FROM records", max_rows=5)
            with pytest.raises(TimeoutError):
                read.result(timeout=0.25)
        finally:
            child.stdin.close()
        assert read.result(timeout=6).rows == [[42]]
        assert child.wait(timeout=5) == 0


def test_lock_failure_prevents_file_open(tmp_path):
    path = tmp_path / "locked.duckdb"
    db = DuckDBAdapter(ConnectionConfig(path=str(path)))
    with patch(
        "app.modules.connectors.adapters.duckdb.FileLock.acquire",
        side_effect=Timeout("private"),
    ):
        with pytest.raises(AdapterError, match="busy"):
            db.execute_statement("CREATE TABLE records(id int)")
        assert not path.exists()
    with pytest.raises(AdapterError):
        db.execute_statement("SELECT * FROM missing_table")
    assert db.execute_query("SELECT 1", max_rows=1).rows == [[1]]
