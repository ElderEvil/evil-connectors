import pytest

from app.modules.connectors.adapters import ConnectionConfig, SQLAdapter, build_adapter
from app.modules.connectors.models import ConnectorDriver


@pytest.mark.parametrize("driver", ["sqlite", "duckdb"])
def test_composite_key(driver, tmp_path):
    db = build_adapter(
        ConnectorDriver(driver), ConnectionConfig(path=str(tmp_path / "example.db"))
    )
    assert isinstance(db, SQLAdapter)
    db.execute_statement("CREATE TABLE customers (a INT,b INT,PRIMARY KEY (a,b))")
    db.execute_statement(
        "CREATE TABLE orders (x INT,y INT, FOREIGN KEY(x,y) REFERENCES customers(a,b))"
    )
    keys = db.foreign_keys("main")
    assert len(keys) == 1
    assert keys[0].columns == ["x", "y"]
    assert keys[0].referenced_columns == ["a", "b"]
    assert keys[0].referenced_table == "customers"
