from pathlib import Path
from unittest.mock import Mock

import duckdb
import pytest
from evillab_kit import InvalidInput

from app.modules.storage.preview import MAX_BYTES, preview_object


def preview(name: str, data: bytes):
    adapter = Mock()
    adapter.details.return_value.size = len(data)
    adapter.download.return_value = iter([data])
    return preview_object(adapter, "bucket", name)


def test_preview_formats(tmp_path: Path):
    result = preview("sample.json", b'[{"id":1},{"label":"abc"}]')
    assert result.columns == ["id", "label"]
    assert result.rows == [[1, None], [None, "abc"]]
    assert preview("data.json", b"[1,2]").rows == [[1], [2]]
    assert preview("test.csv", b"title\n" + b"line\n" * 51).truncated
    path = tmp_path / "test.parquet"
    duckdb.execute("COPY (SELECT 42 AS answer) TO ? (FORMAT PARQUET)", [str(path)])
    assert preview("test.parquet", path.read_bytes()).rows == [[42]]


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("x.csv", b"id\na,b"),
        ("x.csv", b"x" * (MAX_BYTES + 1)),
        ("x.png", b""),
        ("x.json", b"bad"),
        ("x.parquet", b"bad"),
    ],
    ids=["width", "size", "format", "json", "parquet"],
)
def test_preview_errors(name, data):
    with pytest.raises(InvalidInput):
        preview(name, data)
