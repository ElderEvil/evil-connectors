from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.core.config import settings
from app.modules.dashboard.models import QueryRun, SavedQuery
from tests.api.routes.test_connectors import _db_payload
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email

ROOT = settings.API_V1_STR
DASH = ROOT + "/dashboard"


def test_personal_dashboard(client: TestClient, normal_user_token_headers, db: Session):
    owner = normal_user_token_headers
    email = random_email()
    other = authentication_token_from_email(client=client, db=db, email=email)
    cid = client.post(
        ROOT + "/connectors/", headers=owner, json=_db_payload(name=str(uuid4()))
    ).json()["id"]
    source = f"{ROOT}/connectors/{cid}"
    actions = f"{DASH}/connections/{cid}"
    assert client.get(DASH).status_code == 401
    assert client.post(actions + "/visit", headers=other).status_code == 403
    assert client.put(
        source + "/grants", headers=owner, json={"email": email}
    ).is_success
    assert client.post(actions + "/visit", headers=other).status_code == 204
    assert client.put(actions + "/pin?pinned=true", headers=other).status_code == 204
    sql = "SELECT 'private-literal' AS value"
    saved = client.post(
        actions + "/queries", headers=other, json={"name": "Personal", "sql": sql}
    )
    assert saved.status_code == 201, saved.text
    qid = saved.json()["id"]
    assert client.get(actions + "/queries/" + qid, headers=other).json()["sql"] == sql
    assert client.get(actions + "/queries/" + qid, headers=owner).status_code == 404
    assert client.delete(DASH + "/queries/" + qid, headers=owner).status_code == 404
    assert sql not in db.get(SavedQuery, UUID(qid)).sql_encrypted
    change = {"name": "Revenue", "folder": " Work ", "sql": "SELECT 99"}
    target = DASH + "/queries/" + qid
    assert client.put(target, headers=owner, json=change).status_code == 404
    assert client.put(target, headers=other, json=change).json()["folder"] == "Work"
    assert client.get(actions + "/queries/" + qid, headers=other).json() == {
        **change,
        "folder": "Work",
    }
    assert "SELECT 99" not in client.get(DASH, headers=other).text
    assert client.post(source + "/query", headers=other, json={"sql": sql}).is_success
    assert not client.post(
        source + "/query", headers=other, json={"sql": "select 1/0"}
    ).is_success
    with patch("app.modules.connectors.service.build_adapter") as adapter:
        response = client.get(DASH, headers=other)
        adapter.assert_not_called()
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    conn = data["connections"][0]
    assert conn["pinned"] and conn["shared"] and conn["last_used"]
    assert [x["success"] for x in data["runs"]] == [False, True]
    assert data["runs"][1]["rows"] == 1 and data["runs"][1]["snippet"] == sql
    assert len(data["activity"]) == 7
    assert sum(x["succeeded"] + x["failed"] for x in data["activity"]) == 2
    assert all(
        "private-literal" not in r.snippet_encrypted
        for r in db.exec(select(QueryRun).where(QueryRun.connector_id == UUID(cid)))
    )
    assert "private-literal" not in client.get(DASH, headers=owner).text
    uid = client.get(ROOT + "/users/me", headers=other).json()["id"]
    assert client.delete(source + "/grants/" + uid, headers=owner).is_success
    hidden = client.get(DASH, headers=other).json()
    assert hidden["runs"] == hidden["connections"] == hidden["saved"] == []
    assert not any(d["succeeded"] or d["failed"] for d in hidden["activity"])
    assert client.get(actions + "/queries/" + qid, headers=other).status_code == 404


def test_dashboard_api_keys_and_cleanup(client, superuser_token_headers):
    owner = superuser_token_headers
    cid = client.post(
        ROOT + "/connectors/", headers=owner, json=_db_payload(name=str(uuid4()))
    ).json()["id"]
    source = f"{ROOT}/connectors/{cid}"
    token = client.post(
        source + "/keys", headers=owner, json={"name": "key", "can_write": True}
    ).json()["token"]
    key = {"Authorization": "Bearer " + token}
    assert client.get(DASH, headers=key).status_code == 403
    assert client.delete(DASH + "/history", headers=key).status_code == 403
    assert client.post(
        source + "/execute", headers=key, json={"sql": "SELECT 'private api value'"}
    ).is_success
    response = client.get(DASH, headers=owner)
    assert "private api value" not in response.text
    run = response.json()["runs"][0]
    assert run["write"] and run["snippet"] is None and run["success"]
    assert client.delete(DASH + "/history", headers=owner).is_success
    assert not client.get(DASH, headers=owner).json()["runs"]
    assert client.delete(source, headers=owner).is_success
    assert cid not in client.get(DASH, headers=owner).text


def test_bucket_count_is_cached_per_user(
    client, normal_user_token_headers, superuser_token_headers
):
    headers = normal_user_token_headers
    cid = client.post(
        ROOT + "/connectors/",
        headers=headers,
        json={
            "driver": "s3",
            "name": str(uuid4()),
            "endpoint": "https://example.org",
            "access_key_id": "demo",
            "password": "test-secret",
        },
    ).json()["id"]

    def count(actor):
        data = client.get(DASH, headers=actor).json()
        return next(c["bucket_count"] for c in data["connections"] if c["id"] == cid)

    with patch(
        "app.modules.connectors.adapters.s3.S3Adapter.buckets",
        return_value=["first", "second"],
    ) as buckets:
        assert count(headers) is None
        assert client.get(
            f"{ROOT}/connectors/{cid}/storage/buckets", headers=headers
        ).is_success
        assert count(headers) == 2
        assert count(superuser_token_headers) is None
        buckets.assert_called_once()
