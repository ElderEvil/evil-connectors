import asyncio
import json
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlmodel import select

from app.core.config import settings
from app.modules.audit.models import AuditEvent
from app.modules.mcp.server import register_mcp
from tests.api.routes.test_access import create
from tests.api.routes.test_pipeline_triage import provider
from tests.api.routes.test_pipelines import P


def request(client, h, method="tools/list", **params):
    return client.post(
        "/mcp",
        headers={
            "host": "localhost",
            "accept": "application/json, text/event-stream",
            **h,
        },
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
    )


def rpc(client, h, method="tools/list", **params):
    response = request(client, h, method, **params)
    assert response.status_code == 200, response.text
    if "text/event-stream" in response.headers["content-type"]:
        return json.loads(
            next(
                line[6:]
                for line in response.text.splitlines()
                if line.startswith("data: ")
            )
        )
    return response.json()


def call(server, tool, **kwargs):
    response = rpc(*server, "tools/call", name=tool, arguments=kwargs)
    if "error" in response or response["result"].get("isError"):
        raise ToolFailure(str(response))
    return response["result"]["structuredContent"]


class ToolFailure(Exception):
    pass


def bearer(key):
    return {"Authorization": "Bearer " + key["token"]}


@pytest.fixture
def setup(client, normal_user_token_headers, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "CONNECTOR_FILE_ROOT", tmp_path)
    h = normal_user_token_headers
    base = create(client, h)
    cid = base.rsplit("/", 1)[-1]
    key = client.post(base + "/keys", headers=h, json={"name": "mcp"}).json()
    yield h, base, cid, key, (client, bearer(key))
    client.delete(base, headers=h)


def test_catalog_and_audited_reads(setup, client, db):
    h, base, cid, key, server = setup
    handshake = rpc(
        *server,
        "initialize",
        protocolVersion="2025-06-18",
        capabilities={},
        clientInfo={"name": "tests", "version": "1"},
    )
    assert "tools" in handshake["result"]["capabilities"]
    tools = rpc(*server)["result"]["tools"]
    assert {t["name"] for t in tools} == {
        "list_connections",
        "list_schemas",
        "list_tables",
        "list_relationships",
        "describe_table",
        "query",
    }
    assert all(t["annotations"]["readOnlyHint"] for t in tools)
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
    with pytest.raises(ToolFailure):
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
    with pytest.raises(ToolFailure):
        call(server, "query", connection_id=cid, sql="SELECT 1", max_rows=101)


def test_scope_and_revocation(setup, client):
    h, base, cid, key, server = setup
    assert request(client, {}).status_code == 401
    assert request(client, {"Authorization": "Bearer ec_invalid"}).status_code == 401
    assert request(
        client, {**bearer(key), "host": "untrusted.example"}
    ).status_code in (400, 403, 421)
    assert request(
        client, {**bearer(key), "origin": "https://untrusted.example"}
    ).status_code in (400, 403)
    with pytest.raises(ToolFailure):
        call(server, "list_schemas", connection_id=str(uuid4()))
    with pytest.raises(ToolFailure):
        call(server, "list_pipelines")
    with pytest.raises(ToolFailure):
        call((client, h), "query", connection_id=cid, sql="SELECT 1")
    write = client.post(
        base + "/keys", headers=h, json={"name": "write", "can_write": True}
    ).json()
    assert request(client, bearer(write)).status_code == 401
    assert client.delete(base + "/keys/" + key["id"], headers=h).is_success
    assert (
        request(
            *server, "tools/call", name="list_connections", arguments={}
        ).status_code
        == 401
    )


@pytest.fixture
def mcp_without_jev(monkeypatch):
    monkeypatch.setattr(settings, "JEV_ENABLED", False)
    api = FastAPI()
    register_mcp(api)
    with TestClient(api) as client:
        yield client


def test_pipeline_authorization_and_jev(
    setup, client, monkeypatch, superuser_token_headers, mcp_without_jev
):
    h, base, cid, key, _ = setup
    headers = {**h, "X-Connector-Keys": key["token"]}
    server = mcp_without_jev, headers
    assert {t["name"] for t in rpc(*server)["result"]["tools"]} == {
        "list_pipelines",
        "pipeline_history",
        "check_destination",
    }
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
    with pytest.raises(ToolFailure):
        call(server, "pipeline_history", pipeline_id=pid)
    grant = client.post(other + "/keys", headers=h, json={"name": "read"}).json()
    headers["X-Connector-Keys"] += "," + grant["token"]
    with pytest.raises(ToolFailure):
        call(
            (client, {**headers, **superuser_token_headers}),
            "pipeline_history",
            pipeline_id=pid,
        )
    assert client.post(P + pid + "/run", headers=h).json()["status"] == "failed"
    assert call(server, "list_pipelines")["result"][0]["id"] == pid
    run = call(server, "pipeline_history", pipeline_id=pid, failed_only=True)["result"][
        0
    ]
    assert "error" not in run and "output" not in run
    assert not run["jev_available"]
    args = {"pipeline_id": pid, "run_id": run["id"]}
    assert call(server, "check_destination", **args) == {
        "status": "missing",
        "missing_columns": [],
    }
    monkeypatch.setattr(settings, "JEV_ENABLED", True)
    monkeypatch.setenv("TYPESAFE_API_KEY", "mock-only")
    enabled = FastAPI()
    register_mcp(enabled)
    with (
        TestClient(enabled) as other_client,
        patch("app.modules.pipelines.jev.httpx.post", return_value=provider()) as post,
    ):
        server = other_client, headers
        assert "assess_failure" in {t["name"] for t in rpc(*server)["result"]["tools"]}
        assert call(server, "pipeline_history", pipeline_id=pid)["result"][0][
            "jev_available"
        ]
        with pytest.raises(ToolFailure):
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
    server = mcp_without_jev, headers
    with pytest.raises(ToolFailure):
        call(server, "pipeline_history", pipeline_id=pid)
    client.delete(P + pid, headers=h)
    client.delete(other, headers=h)


def test_size_and_error_masking(setup):
    _, _, cid, _, server = setup
    with pytest.raises(ToolFailure) as error:
        call(server, "query", connection_id=cid, sql="SELECT * FROM private_canary")
    assert "private_canary" not in str(error.value)
    with pytest.raises(ToolFailure, match="512 KiB"):
        call(server, "query", connection_id=cid, sql="SELECT hex(zeroblob(270000))")


def test_streamable_http_sdk(setup):
    _, _, cid, key, _ = setup
    api = FastAPI()
    register_mcp(api)

    async def exercise():
        async with (
            api.router.lifespan_context(api),
            httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=api), headers=bearer(key)
            ) as http,
            streamable_http_client("http://localhost/mcp", http_client=http) as (
                read,
                write,
            ),
            ClientSession(read, write, read_timeout_seconds=10) as session,
        ):
            await session.initialize()
            assert len((await session.list_tools()).tools) == 6
            result = await session.call_tool(
                "query", {"connection_id": cid, "sql": "SELECT 42"}
            )
            assert not result.is_error and result.structured_content["rows"] == [[42]]

    asyncio.run(exercise())
