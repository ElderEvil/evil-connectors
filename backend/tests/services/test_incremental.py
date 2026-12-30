from pathlib import Path

import pytest

from app.modules.connectors.adapters import (
    ConnectionConfig,
    DuckDBAdapter,
    SQLiteAdapter,
)
from app.modules.connectors.adapters.base import ReadWindow


@pytest.mark.parametrize("driver", [SQLiteAdapter, DuckDBAdapter])
def test_file_sync(tmp_path: Path, driver):
    adapter = driver(ConnectionConfig(path=str(tmp_path / "sync.db")))
    adapter.execute_statement(
        "CREATE TABLE dst(id INTEGER PRIMARY KEY,label TEXT, untouched INTEGER DEFAULT 7)"
    )
    adapter.execute_statement("INSERT INTO dst VALUES(2,'old',22)")
    batch = adapter.execute_query(
        "SELECT 1 AS id, 'skip' AS label UNION ALL SELECT 2,'new' UNION ALL SELECT 3,'insert'",
        max_rows=5,
        window=ReadWindow("id", 1),
    )
    assert batch.rows == [[2, "new"], [3, "insert"]]
    for _ in range(2):
        adapter.append_rows("dst", batch, upsert_key="id")
    assert adapter.execute_query("SELECT * FROM dst ORDER BY id", max_rows=5).rows == [
        [2, "new", 22],
        [3, "insert", 7],
    ]
