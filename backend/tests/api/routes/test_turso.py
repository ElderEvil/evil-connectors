import json
import os
from unittest.mock import patch
from uuid import uuid4

import httpx
import pytest

from app.core.config import settings
from app.modules.connectors.adapters.base import (
    AdapterError,
    ConnectionConfig,
    ReadWindow,
)
from app.modules.connectors.adapters.turso import TursoAdapter
from app.modules.connectors.schemas import QueryResult

ROOT = settings.API_V1_STR + "/connectors/"
URL = "libsql://demo.turso.io"
TOKEN = "example-test-token"


def test_turso_tokens(client, normal_user_token_headers):
    h = normal_user_token_headers
    body = {"name": str(uuid4()), "driver": "turso", "endpoint": URL}
    assert client.post(ROOT, headers=h, json=body).status_code == 422
    body["password"] = TOKEN
    for url in [
        "http://remote.example",
        "libsql://user@db",
        "https://db/secret",
        "https://db?token=x",
        "file:///db",
        "https://db:99999",
    ]:
        assert (
            client.post(ROOT, headers=h, json={**body, "endpoint": url}).status_code
            == 422
        )
    saved = client.post(ROOT, headers=h, json=body)
    assert saved.is_success and TOKEN not in saved.text and saved.json()["has_password"]
    base = ROOT + saved.json()["id"]
    assert client.put(base, headers=h, json={"name": str(uuid4())}).is_success
    for change in [
        {"password": None},
        {"driver": "sqlite", "path": "x.db"},
        {"endpoint": "https://other"},
    ]:
        assert client.put(base, headers=h, json=change).status_code == 422
    with patch("httpx.AsyncHTTPTransport.handle_async_request") as send:
        assert (
            client.post(
                ROOT + "test",
                headers=h,
                json={
                    "driver": "turso",
                    "endpoint": "https://other",
                    "connector_id": saved.json()["id"],
                },
            ).status_code
            == 422
        )
        send.assert_not_called()
        for status in (401, 403):
            send.return_value = httpx.Response(status, text=TOKEN)
            denied = client.post(base + "/test", headers=h)
            assert not denied.json()["ok"] and TOKEN not in denied.text
            assert "Turso denied access" in denied.json()["message"]
            request = send.call_args.args[0]
            assert str(request.url) == "https://demo.turso.io/v2/pipeline"
            assert request.headers["Authorization"] == "Bearer " + TOKEN
        send.return_value = httpx.Response(
            302, headers={"location": "https://other.example"}
        )
        assert not client.post(base + "/test", headers=h).json()["ok"]
        assert send.call_count == 3


def test_turso_wire():
    adapter = TursoAdapter(ConnectionConfig(endpoint=URL, password=TOKEN))
    data = {
        "cols": [{"name": "n"}],
        "rows": [[{"type": "integer", "value": "42"}], [{"type": "null"}]],
        "affected_row_count": 0,
    }
    with patch("httpx.AsyncHTTPTransport.handle_async_request") as send:

        def respond():
            raw = json.dumps(
                {"results": [{"type": "ok", "response": {"result": data}}]}
            ).encode()
            send.return_value = httpx.Response(200, stream=httpx.ByteStream(raw))

        respond()
        result = adapter.execute_query("select 42", max_rows=1)
        assert result.rows == [[42]] and result.truncated
        assert (
            "LIMIT 2"
            in json.loads(send.call_args.args[0].content)["requests"][0]["stmt"]["sql"]
        )
        respond()
        adapter.append_rows(
            "reviews",
            QueryResult(
                columns=["notes", "score"],
                rows=[["O'Hara", 4]],
                row_count=1,
                duration_ms=1,
            ),
        )
        stmt = json.loads(send.call_args.args[0].content)["requests"][0]["stmt"]
        assert "O'Hara" not in stmt["sql"] and stmt["args"][0]["value"] == "O'Hara"
        send.return_value = httpx.Response(
            200, headers={"Content-Length": str(16 * 1024 * 1024 + 1)}
        )
        with pytest.raises(AdapterError, match="Turso response exceeds 16 MiB"):
            adapter.execute_query("select 42", max_rows=1)
        with pytest.raises(AdapterError):
            adapter.execute_statement("select 1;select 2")


def test_live_turso():
    token = os.getenv("EC_TEST_TURSO_TOKEN")
    if not token:
        pytest.skip("Requires a disposable local libSQL database")
    adapter = TursoAdapter(
        ConnectionConfig(endpoint="http://127.0.0.1:58080", password=token)
    )
    name = "check_" + uuid4().hex
    assert adapter.test_connection().ok
    adapter.execute_statement(
        f"CREATE TABLE {name}(id INTEGER PRIMARY KEY, parent INTEGER REFERENCES {name}(id), note TEXT)"
    )
    try:
        assert "main" in adapter.list_schemas()
        assert name in [t.name for t in adapter.list_tables("main")]
        assert adapter.list_columns("main", name)[0].is_primary_key
        assert any(f.table == name for f in adapter.foreign_keys("main"))
        adapter.append_rows(
            name,
            QueryResult(
                columns=["id", "parent", "note"],
                rows=[[1, None, "Ada"], [2, 1, "O'Hara"]],
                row_count=2,
                duration_ms=0,
            ),
        )
        with pytest.raises(AdapterError):
            adapter.execute_query(
                f"WITH v AS (SELECT 1) DELETE FROM {name}", max_rows=5
            )
        assert adapter.execute_query(
            f"SELECT id FROM {name}", max_rows=5, window=ReadWindow("id", 1)
        ).rows == [[2]]
        update = adapter.execute_query("SELECT 1 AS id, 'updated' AS note", max_rows=5)
        adapter.append_rows(name, update, upsert_key="id")
        assert adapter.execute_query(
            f"SELECT note FROM {name} WHERE id=1", max_rows=1
        ).rows == [["updated"]]
        assert adapter.fetch_rows("main", name, limit=1, offset=0).truncated
        assert adapter.execute_query(
            f"SELECT note FROM {name} WHERE id=2", max_rows=2
        ).rows == [["O'Hara"]]
    finally:
        adapter.execute_statement(f"DROP TABLE {name}")
