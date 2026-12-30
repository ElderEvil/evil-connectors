from pathlib import Path
from unittest.mock import Mock

import duckdb
import pytest
from evillab_kit import InvalidInput

from app.modules.storage import query


def storage_for(files):
    storage = Mock()
    storage.details.side_effect = lambda bucket, key: Mock(
        size=len(files[key]), etag='"current"'
    )
    storage.download.side_effect = lambda bucket, key, etag: iter([files[key]])
    return storage


def test_storage_join_and_paging(tmp_path: Path):
    parquet = tmp_path / "sales.parquet"
    duckdb.execute(
        "COPY (SELECT 1 AS id, 5 AS amount) TO ? (FORMAT PARQUET)", [str(parquet)]
    )
    files = {
        "2026/a.csv": b"id,units\n1,2\n",
        "2026/b.csv": b"id,units\n1,4\n",
        "O'Brien.json": b'[{"id":1,"city":"Kyiv"}]',
        "sales.parquet": parquet.read_bytes(),
    }
    storage = storage_for(files)
    storage.objects.side_effect = [
        Mock(
            objects=[Mock(key="2026/a.csv"), Mock(key="2026/c.txt")], next_token="next"
        ),
        Mock(objects=[Mock(key="2026/b.csv")], next_token=None),
    ]
    result = query.query_objects(
        storage,
        """
        WITH orders AS (SELECT * FROM read_csv('s3://demo/2026/*.csv'))
        SELECT 'ö',city,sum(amount*units) AS revenue FROM orders
        JOIN read_json('s3://demo/O''Brien.json') USING (id)
        JOIN read_parquet('s3://demo/sales.parquet') USING (id)
        GROUP BY city
    """,
        1,
    )
    assert result.rows == [["ö", "Kyiv", 30]]
    assert result.columns[-1] == "revenue"
    storage.objects.assert_called_with("demo", "2026/", "next", 500)
    assert storage.download.call_count == 4


CSV = "read_csv('s3://demo/orders.csv')"


def test_repeated_source_and_limit():
    storage = storage_for({"orders.csv": b"id\n1\n2\n"})
    result = query.query_objects(
        storage, f"SELECT * FROM {CSV} a JOIN {CSV} b USING(id) ORDER BY id", 1
    )
    assert result.truncated and result.rows == [[1]] and result.row_count == 1
    storage.download.assert_called_once_with("demo", "orders.csv", '"current"')


@pytest.mark.parametrize(
    "sql",
    [
        f"SELECT * FROM {CSV}; SELECT 2",
        f"COPY (SELECT * FROM {CSV}) TO 'file.csv'",
        f"SELECT 1 /* {CSV} */",
        "SELECT $$read_csv('s3://demo/orders.csv')$$",
        "SELECT * FROM read_json('s3://demo/x.csv')",
        "SELECT * FROM read_csv('s3://demo/../file.csv')",
        "SELECT * FROM read_csv('s3://demo/*/file.csv')",
        "SELECT * FROM read_csv('https://example.org/x.csv')",
    ],
)
def test_reject_before_fetch(sql):
    storage = Mock()
    with pytest.raises(InvalidInput):
        query.query_objects(storage, sql, 1)
    assert not storage.mock_calls


def test_unrelated_path_is_inaccessible(tmp_path: Path):
    other = tmp_path / "other.csv"
    other.write_text("id\n42\n")
    with pytest.raises(InvalidInput, match="disabled|permission|Permission"):
        query.query_objects(
            storage_for({"orders.csv": b"id\n1\n"}),
            f"SELECT * FROM {CSV}, read_csv('{other}')",
            1,
        )


def test_query_bounds(monkeypatch):
    storage = storage_for({"orders.csv": b"id\n1\n"})
    monkeypatch.setattr(query, "MAX_BYTES", 3)
    with pytest.raises(InvalidInput, match="MiB"):
        query.query_objects(storage, f"SELECT * FROM {CSV}", 1)
    storage.download.assert_not_called()
    storage.details.side_effect = None
    storage.details.return_value.size = 1
    with pytest.raises(InvalidInput, match="MiB"):
        query.query_objects(storage, f"SELECT * FROM {CSV}", 1)
    for count in (0, 33):
        storage.objects.return_value = Mock(
            objects=[Mock(key=f"{n}.csv") for n in range(count)], next_token=None
        )
        with pytest.raises(InvalidInput, match="No objects|32 objects"):
            query.query_objects(storage, "SELECT * FROM read_csv('s3://demo/*.csv')", 1)
