from datetime import timedelta
from uuid import UUID

import pytest
from evillab_kit import utcnow
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import select

from app.core.config import settings
from app.modules.audit.models import AuditEvent
from app.modules.mcp.server import register_mcp
from app.modules.permissions.models import ConnectorKey
from app.modules.tokens.models import PersonalToken
from tests.api.routes.test_access import create
from tests.api.routes.test_pipelines import P
from tests.api.test_mcp import ToolFailure, bearer, call, request, rpc

T = f"{settings.API_V1_STR}/tokens/"


@pytest.fixture
def pair(client, normal_user_token_headers, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "CONNECTOR_FILE_ROOT", tmp_path)
    h = normal_user_token_headers
    bases = [create(client, h), create(client, h, "duckdb")]
    yield h, bases, [b.rsplit("/", 1)[1] for b in bases]
    for token in client.get(T, headers=h).json():
        client.delete(T + token["id"], headers=h)
    for b in bases:
        client.delete(b, headers=h)


def issue(client, h, ids, **kwargs):
    result = client.post(
        T, headers=h, json={"name": "mcp", "connector_ids": ids, **kwargs}
    )
    assert result.status_code == 201
    assert result.headers["cache-control"] == "no-store"
    return result.json()


def names(server):
    return {tool["name"] for tool in rpc(*server)["result"]["tools"]}


def test_personal_token_limits_and_revocation(
    client, pair, db, superuser_token_headers
):
    h, bases, ids = pair
    data = issue(client, h, ids)
    server = client, bearer(data)
    secret = data["token"]
    assert secret.startswith("ecp_")
    assert secret not in client.get(T, headers=h).text
    assert "digest" not in client.get(T, headers=h).text
    assert client.get(T, headers=bearer(data)).status_code == 401
    assert client.get(bases[0], headers=bearer(data)).status_code == 401
    assert (
        client.delete(T + data["id"], headers=superuser_token_headers).status_code
        == 404
    )
    assert "query" not in names(server)
    assert {c["id"] for c in call(server, "list_connections")["result"]} == set(ids)
    assert call(server, "list_schemas", connection_id=ids[0])["schemas"] == ["main"]
    with pytest.raises(ToolFailure):
        call(server, "query", connection_id=ids[0], sql="SELECT 1")
    assert client.delete(T + data["id"], headers=h).status_code == 204
    assert request(*server).status_code == 401
    events = db.exec(
        select(AuditEvent).where(AuditEvent.key_id == UUID(data["id"]))
    ).all()
    assert len(events) == 4 and {e.action for e in events} == {
        "token.issued",
        "token.revoked",
    }


def test_query_scope_and_expiration(client, pair, db):
    h, _, ids = pair
    data = issue(client, h, ids[:1], catalog=False, query=True)
    server = client, bearer(data)
    assert names(server) == {"query", "list_connections"}
    with pytest.raises(ToolFailure):
        call(server, "query", connection_id=ids[1], sql="SELECT 1")
    with pytest.raises(ToolFailure):
        call(server, "list_schemas", connection_id=ids[0])
    with pytest.raises(ToolFailure):
        call(
            server, "query", connection_id=ids[0], sql="CREATE TABLE secret(id integer)"
        )
    assert call(server, "query", connection_id=ids[0], sql="SELECT 1")["rows"] == [[1]]
    tid = UUID(data["id"])
    events = db.exec(
        select(AuditEvent).where(
            AuditEvent.key_id == tid, AuditEvent.action == "sql.query"
        )
    ).all()
    assert {e.success for e in events} == {True, False}
    token = db.get(PersonalToken, tid)
    assert token.digest != data["token"]
    token.expires_at = utcnow() - timedelta(hours=1)
    db.add(token)
    db.commit()
    assert request(*server).status_code == 401


def test_owner_and_scope_validation(client, pair, superuser_token_headers):
    h, bases, ids = pair
    body = {"name": "sample", "connector_ids": ids}
    for invalid in (
        {"days": 0},
        {"catalog": False},
        {"can_write": True},
        {"assess": True},
        {"connector_ids": []},
    ):
        assert client.post(T, headers=h, json={**body, **invalid}).status_code == 422
    assert client.post(T, headers=superuser_token_headers, json=body).status_code == 403
    token = issue(client, h, ids)
    server = client, bearer(token)
    assert client.delete(bases[0], headers=h).is_success
    assert [v["id"] for v in call(server, "list_connections")["result"]] == ids[1:]
    assert client.delete(bases[1], headers=h).is_success
    assert request(*server).status_code == 401


def test_pipeline_scope_requires_both_endpoints(client, pair, monkeypatch):
    h, bases, ids = pair
    job = client.post(
        P,
        headers=h,
        json={
            "name": "transfer",
            "source_id": ids[0],
            "destination_id": ids[1],
            "target": "missing",
            "sql": "SELECT 1 AS id",
        },
    ).json()
    pid = job["id"]
    assert client.post(P + pid + "/run", headers=h).json()["status"] == "failed"
    key = client.post(bases[1] + "/keys", headers=h, json={"name": "other"}).json()
    partial = issue(client, h, ids[:1], catalog=False, pipelines=True)
    limited = client, {**bearer(partial), "X-Connector-Keys": key["token"]}
    assert call(limited, "list_pipelines")["result"] == []
    with pytest.raises(ToolFailure):
        call(limited, "pipeline_history", pipeline_id=pid)
    monkeypatch.setattr(settings, "JEV_ENABLED", True)
    monkeypatch.setenv("TYPESAFE_API_KEY", "mock-only")
    app = FastAPI()
    register_mcp(app)
    with TestClient(app) as mcp:
        server = mcp, bearer(issue(client, h, ids, catalog=False, pipelines=True))
        assert names(server) == {
            "list_pipelines",
            "pipeline_history",
            "check_destination",
        }
        run = call(server, "pipeline_history", pipeline_id=pid)["result"][0]
        assert not run["jev_available"]
        with pytest.raises(ToolFailure):
            call(server, "assess_failure", pipeline_id=pid, run_id=run["id"])
        enabled = (
            mcp,
            bearer(issue(client, h, ids, catalog=False, pipelines=True, assess=True)),
        )
        assert "assess_failure" in names(enabled)
        assert call(enabled, "pipeline_history", pipeline_id=pid)["result"][0][
            "jev_available"
        ]
    client.delete(P + pid, headers=h)


def test_existing_token_digests(client, pair, db):
    owner, bases, ids = pair
    scoped = client.post(
        bases[0] + "/keys", headers=owner, json={"name": "legacy"}
    ).json()
    personal = issue(client, owner, ids)
    key = db.get(ConnectorKey, UUID(scoped["id"]))
    token = db.get(PersonalToken, UUID(personal["id"]))
    assert key and token
    key.digest = "2908227872081d016d85c7f967b8b82b37622d09c10c61dec0978cf71b5e0a45"
    token.digest = "09f62404d38299a5f4b80cef30b02ab2fd2e8fa692ad9f4e727afe3052a4fe93"
    db.commit()
    assert (
        client.get(
            bases[0] + "/catalog/schemas",
            headers={"Authorization": "Bearer ec_" + "A" * 43},
        ).status_code
        == 200
    )
    server = client, {"Authorization": "Bearer ecp_" + "A" * 43}
    assert {c["id"] for c in call(server, "list_connections")["result"]} == set(ids)
