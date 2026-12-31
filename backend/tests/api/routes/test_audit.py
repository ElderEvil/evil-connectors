from datetime import timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from evillab_kit import utcnow
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.modules.audit.models import AuditEvent
from app.modules.audit.repository import AuditRepository
from app.modules.audit.service import AuditService
from tests.api.routes.test_access import create
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email

AUDIT = settings.API_V1_STR + "/audit/"


def test_access_and_execution_audit(
    client,
    db,
    normal_user_token_headers,
    superuser_token_headers,
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(settings, "CONNECTOR_FILE_ROOT", tmp_path)
    owner = normal_user_token_headers
    admin = superuser_token_headers
    owner_id = client.get(settings.API_V1_STR + "/users/me", headers=owner).json()["id"]
    admin_id = client.get(settings.API_V1_STR + "/users/me", headers=admin).json()["id"]
    base = create(client, owner)
    cid = base.split("/")[-1]
    url = AUDIT + "?connector_id=" + cid
    email = random_email()
    authentication_token_from_email(client=client, db=db, email=email)
    for write in [False, False, True]:
        res = client.put(
            base + "/grants", headers=admin, json={"email": email, "can_write": write}
        )
        assert res.status_code == 200
    uid = res.json()["user_id"]
    assert client.delete(base + "/grants/" + uid, headers=owner).status_code == 204
    key = client.post(
        base + "/keys",
        headers=owner,
        json={"name": "never-log-this", "can_write": True},
    ).json()
    headers = {"Authorization": "Bearer " + key["token"]}
    assert client.get(url, headers=headers).status_code == 401
    assert client.get(url, headers=owner).status_code == 403
    sql = "CREATE TABLE never_log_me (id int)"
    written = client.post(base + "/execute", headers=headers, json={"sql": sql})
    assert written.status_code == 200
    assert (
        client.post(base + "/execute", headers=headers, json={"sql": sql}).status_code
        >= 400
    )
    assert (
        client.post(
            base + "/query",
            headers={**headers, "X-Request-ID": "never-log-this"},
            json={"sql": "SELECT 42"},
        ).status_code
        == 200
    )
    assert client.delete(base + "/keys/" + key["id"], headers=owner).status_code == 204
    response = client.get(url, headers=admin)
    assert response.headers["cache-control"] == "no-store"
    for hidden in [key["token"], key["name"], email, "never_log_me", "SELECT 42"]:
        assert hidden not in response.text
    events = response.json()[::-1]
    assert [e["action"] for e in events] == [
        "grant.created",
        "grant.changed",
        "grant.revoked",
        "key.issued",
        "sql.execute",
        "sql.execute",
        "sql.query",
        "key.revoked",
    ]
    assert events[0]["actor_id"] == admin_id and events[0]["grantee_id"] == uid
    assert events[1]["previous_write"] is False and events[1]["can_write"] is True
    assert events[3]["expires_at"] == key["expires_at"]
    assert events[4]["actor_id"] == owner_id
    assert events[4]["request_id"] == written.headers["x-request-id"]
    assert events[4]["success"] and events[5]["success"] is False
    assert events[6]["request_id"] is None and events[6]["rows"] == 1
    assert client.get(
        AUDIT + "?key_id=" + key["id"] + "&limit=2&skip=1", headers=admin
    ).json() == [events[6], events[5]]
    assert client.get(AUDIT + "?key_id=" + str(uuid4()), headers=admin).json() == []
    assert {e["key_id"] for e in events[3:]} == {key["id"]}


def test_unknown_write_outcome_and_retention(
    client,
    db,
    normal_user_token_headers,
    superuser_token_headers,
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(settings, "CONNECTOR_FILE_ROOT", tmp_path)
    h = normal_user_token_headers
    base = create(client, h)
    cid = base.split("/")[-1]
    sql = {"sql": "CREATE TABLE notes(id int)"}
    with patch.object(AuditRepository, "finish", side_effect=SQLAlchemyError):
        assert client.post(base + "/execute", headers=h, json=sql).status_code == 200
    url = AUDIT + "?connector_id=" + cid
    events = client.get(url, headers=superuser_token_headers).json()
    assert (
        len(events) == 1
        and events[0]["success"] is None
        and events[0]["key_id"] is None
    )
    old = db.get(AuditEvent, UUID(events[0]["id"]))
    old.occurred_at = utcnow() - timedelta(days=91)
    db.commit()
    with pytest.raises(ValueError):
        AuditService(db).prune(0)
    assert (
        client.post(
            base + "/execute", headers=h, json={"sql": "INSERT INTO notes VALUES(1)"}
        ).status_code
        == 200
    )
    AuditService(db).prune(90)
    kept = client.get(url, headers=superuser_token_headers).json()
    assert len(kept) == 1 and kept[0]["rows"] == 1 and kept[0]["success"]
