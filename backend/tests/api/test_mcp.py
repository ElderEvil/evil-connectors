import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx
import pytest
from sqlmodel import select

from app.core.config import settings
from app.main import app
from app.modules.audit.models import AuditEvent
from tests.api.routes.test_access import create
from tests.api.routes.test_pipeline_triage import provider
from tests.api.routes.test_pipelines import P

pytest.importorskip("mcp")
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.server.mcpserver.exceptions import ToolError

from app.modules.mcp.client import MAX_BYTES, Config
from app.modules.mcp.server import create_server


@pytest.fixture
def setup(client, normal_user_token_headers, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "CONNECTOR_FILE_ROOT", tmp_path)
    h = normal_user_token_headers
    base = create(client, h)
    cid = base.rsplit("/", 1)[-1]
    key = client.post(base + "/keys", headers=h, json={"name": "mcp"}).json()
    path = tmp_path / "keys"
    path.write_text(json.dumps({cid: key["token"]}))
    path.chmod(0o600)
    config = Config("https://app.test", path)
    yield h, base, cid, key, config
    client.delete(base, headers=h)


def call(server, tool, **kwargs):
    return asyncio.run(server.call_tool(tool, kwargs)).structured_content


def bridge(config):
    return create_server(config, transport=httpx.ASGITransport(app=app))


def test_catalog_and_audited_reads(setup, client, db):
    h, base, cid, key, config = setup
    server = bridge(config)
    tools = asyncio.run(server.list_tools())
    assert {t.name for t in tools} == {
        "list_connections",
        "list_schemas",
        "list_tables",
        "list_relationships",
        "describe_table",
        "query",
    }
    assert all(t.annotations.read_only_hint for t in tools)
    for sql in [
        "CREATE TABLE orders (id INTEGER PRIMARY KEY, label TEXT DEFAULT 'private')",
        "INSERT INTO orders VALUES (1, 'one'),(2, 'two')",
    ]:
        assert client.post(base + "/execute", headers=h, json={"sql": sql}).is_success
    source = call(server, "list_connections")["result"][0]
    assert source["id"] == cid and set(source) == {"id", "driver", "name"}
    assert call(server, "list_schemas", connection_id=cid)["schemas"] == ["main"]
    assert (
        call(server, "list_tables", connection_id=cid, schema_name="main")["tables"][0][
            "name"
        ]
        == "orders"
    )
    assert (
        call(server, "list_relationships", connection_id=cid, schema_name="main")[
            "foreign_keys"
        ]
        == []
    )
    columns = call(
        server, "describe_table", connection_id=cid, schema_name="main", table="orders"
    )["result"]
    assert (
        columns[0]["is_primary_key"]
        and "private" not in str(columns)
        and "default" not in columns[1]
    )
    with pytest.raises(ToolError):
        call(server, "query", connection_id=cid, sql="DELETE FROM orders")
    result = call(
        server,
        "query",
        connection_id=cid,
        sql="SELECT id FROM orders ORDER BY id",
        max_rows=1,
    )
    assert result["rows"] == [[1]] and result["truncated"]
    events = db.exec(
        select(AuditEvent).where(
            AuditEvent.key_id == UUID(key["id"]), AuditEvent.action == "sql.query"
        )
    ).all()
    assert {e.success for e in events} == {True, False}
    with pytest.raises(ToolError):
        call(server, "query", connection_id=cid, sql="SELECT 1", max_rows=101)


def test_scope_revocation_and_rotation(setup, client):
    h, base, cid, key, config = setup
    server = bridge(config)
    with pytest.raises(ToolError, match="scope"):
        call(server, "list_schemas", connection_id=str(uuid4()))
    assert client.delete(base + "/keys/" + key["id"], headers=h).is_success
    with pytest.raises(ToolError, match="revoked"):
        call(server, "list_connections")
    write = client.post(
        base + "/keys", headers=h, json={"name": "write", "can_write": True}
    ).json()
    config.keys_file.write_text(json.dumps({cid: write["token"]}))
    with pytest.raises(ToolError, match="read-only"):
        call(server, "query", connection_id=cid, sql="SELECT 1")
    config.keys_file.write_text(json.dumps({cid: h["Authorization"]}))
    with pytest.raises(ToolError, match="JSON"):
        call(server, "list_connections")
    config.keys_file.chmod(0o644)
    with pytest.raises(ToolError, match="private"):
        call(server, "list_connections")


def test_pipeline_authorization_and_jev(setup, client, tmp_path, monkeypatch):
    h, base, cid, key, config = setup
    session = tmp_path / "session"
    session.write_text(h["Authorization"].split()[1])
    session.chmod(0o600)
    config = Config(config.origin, config.keys_file, session)
    server = bridge(config)
    assert "assess_failure" not in {t.name for t in asyncio.run(server.list_tools())}
    other = create(client, h, "duckdb")
    dest = other.rsplit("/", 1)[-1]
    job = client.post(
        P,
        headers=h,
        json={
            "name": "transfer",
            "source_id": cid,
            "destination_id": dest,
            "target": "missing",
            "sql": "SELECT 1 AS id",
        },
    ).json()
    pid = job["id"]
    assert call(server, "list_pipelines") == {"result": []}
    with pytest.raises(ToolError, match="scope"):
        call(server, "pipeline_history", pipeline_id=pid)
    grant = client.post(other + "/keys", headers=h, json={"name": "read"}).json()
    config.keys_file.write_text(json.dumps({cid: key["token"], dest: grant["token"]}))
    assert client.post(P + pid + "/run", headers=h).json()["status"] == "failed"
    assert call(server, "list_pipelines")["result"][0]["id"] == pid
    run = call(server, "pipeline_history", pipeline_id=pid, failed_only=True)["result"][
        0
    ]
    assert "error" not in run and "output" not in run
    args = {"pipeline_id": pid, "run_id": run["id"]}
    assert call(server, "check_destination", **args) == {
        "status": "missing",
        "missing_columns": [],
    }
    monkeypatch.setattr(settings, "JEV_ENABLED", True)
    monkeypatch.setenv("TYPESAFE_API_KEY", "mock-only")
    server = bridge(Config(config.origin, config.keys_file, session, True))
    with patch("app.modules.pipelines.jev.httpx.post", return_value=provider()) as post:
        with pytest.raises(ToolError):
            call(server, "assess_failure", **args)
        post.assert_not_called()
        assert client.post(
            other + "/execute",
            headers=h,
            json={"sql": "CREATE TABLE missing(id INTEGER)"},
        ).is_success
        assert call(server, "assess_failure", **args)["choice"] == "destination"
        assert call(server, "pipeline_history", pipeline_id=pid)["result"][0][
            "assessment"
        ]
        post.assert_called_once()
    assert client.delete(other + "/keys/" + grant["id"], headers=h).is_success
    with pytest.raises(ToolError, match="revoked"):
        call(server, "pipeline_history", pipeline_id=pid)
    client.delete(P + pid, headers=h)
    client.delete(other, headers=h)


def test_transport_boundaries(setup):
    _, _, cid, _, config = setup
    for origin in (
        "http://host.example",
        "https://user@host.example",
        "https://host.example/path",
        "https://host.example/?evil",
    ):
        with pytest.raises(ValueError):
            Config(origin, config.keys_file)
    requests = []

    def redirect(request):
        requests.append(request)
        return httpx.Response(
            302, headers={"location": "https://other.example"}, text="private"
        )

    server = create_server(config, transport=httpx.MockTransport(redirect))
    with pytest.raises(ToolError):
        call(
            server, "describe_table", connection_id=cid, schema_name="main", table=".."
        )
    assert not requests
    with pytest.raises(ToolError) as error:
        call(server, "list_connections")
    assert len(requests) == 1 and "private" not in str(error.value)
    server = create_server(
        config,
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, content=b"x" * (MAX_BYTES + 1))
        ),
    )
    with pytest.raises(ToolError, match="512"):
        call(server, "list_connections")


def test_stdio_protocol(tmp_path):
    keys = tmp_path / "keys.json"
    keys.write_text('{"bad":"private-canary"}')
    keys.chmod(0o600)
    process = StdioServerParameters(
        command=sys.executable,
        args=["-m", "app.modules.mcp"],
        cwd=Path(__file__).parents[2],
        env={"EC_MCP_URL": "http://127.0.0.1:8000", "EC_MCP_KEYS_FILE": str(keys)},
    )

    async def exercise():
        async with (
            stdio_client(process) as streams,
            ClientSession(*streams, read_timeout_seconds=20) as session,
        ):
            handshake = await session.initialize()
            assert handshake.server_info.name == "Evil Connectors"
            assert len((await session.list_tools()).tools) == 6
            result = await session.call_tool("list_connections", {})
            assert result.is_error and "private-canary" not in str(result)

    asyncio.run(exercise())


def test_untrusted_api_errors_are_redacted(setup):
    _, _, cid, _, config = setup

    def reply(request):
        if request.url.path.endswith("/query"):
            return httpx.Response(200, json={"rows": ["private-canary"]})
        return httpx.Response(
            200,
            json={
                "id": cid,
                "name": "demo",
                "driver": "sqlite",
                "can_write": False,
                "can_manage": False,
            },
        )

    server = create_server(config, transport=httpx.MockTransport(reply))
    with pytest.raises(ToolError, match="Unexpected Evil Connectors") as failure:
        call(server, "query", connection_id=cid, sql="SELECT 1")
    assert "private-canary" not in str(failure.value)
