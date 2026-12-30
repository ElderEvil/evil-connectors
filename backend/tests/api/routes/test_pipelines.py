from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

from sqlmodel import Session

from app.core.config import settings
from app.core.db import engine
from app.modules.pipelines.models import Pipeline
from app.modules.pipelines.service import run_due
from tests.api.routes.test_connectors import _db_payload
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email

ROOT = settings.API_V1_STR
P = ROOT + "/pipelines/"
C = ROOT + "/connectors/"


def test_transfers(client, db, normal_user_token_headers):
    owner = normal_user_token_headers
    email = random_email()
    other = authentication_token_from_email(client=client, db=db, email=email)

    def connection(actor):
        return client.post(
            C, headers=actor, json=_db_payload(name=str(uuid4()))
        ).json()["id"]

    src = connection(owner)
    dest = connection(other)
    target = "test_" + uuid4().hex

    def execute(sql):
        return client.post(C + dest + "/execute", headers=other, json={"sql": sql})

    body = {
        "name": "Transfer",
        "source_id": src,
        "destination_id": dest,
        "sql": "SELECT 6 AS id, 'Ada''s' AS label",
        "target": target,
        "interval_minutes": 5,
    }

    def create(**overrides):
        return client.post(P, headers=owner, json={**body, **overrides})

    assert create().status_code == 403
    assert create(target="t; DROP TABLE t").status_code >= 400
    assert not create(sql="DELETE FROM t").is_success
    uid = client.get(ROOT + "/users/me", headers=owner).json()

    def grant(write):
        assert client.put(
            C + dest + "/grants",
            headers=other,
            json={"email": uid["email"], "can_write": write},
        ).is_success

    grant(False)
    assert create().status_code == 403
    grant(True)
    assert execute(f"CREATE TABLE {target} (id int,label text)").is_success
    try:
        response = create()
        assert response.status_code == 201, response.text
        job = response.json()
        assert job["next_run"] is None and "sql" not in job
        pid = UUID(job["id"])
        url = P + str(pid)
        assert client.get(url + "/sql", headers=owner).json() == body["sql"]
        assert client.get(url + "/sql", headers=other).status_code == 404
        assert body["sql"] not in db.get(Pipeline, pid).sql_encrypted
        assert client.post(url + "/run", headers=other).status_code == 404
        token = client.post(
            C + src + "/keys", headers=owner, json={"name": "key"}
        ).json()["token"]
        assert (
            client.get(P, headers={"Authorization": "Bearer " + token}).status_code
            == 403
        )
        assert client.post(url + "/run", headers=owner).json()["last_rows"] == 1
        assert execute(f"SELECT * FROM {target}").json()["rows"] == [[6, "Ada's"]]

        def schedule(enabled):
            return client.put(
                url + "/schedule", params={"enabled": enabled}, headers=owner
            ).json()["next_run"]

        assert schedule(True)
        assert schedule(False) is None
        assert schedule(True)

        def tick():
            with Session(engine) as session:
                job = session.get(Pipeline, pid)
                job.next_run = datetime.now(UTC) - timedelta(minutes=1)
                session.commit()
                assert run_due(session)
                assert not run_due(session)

        tick()
        assert execute(f"SELECT count(*) FROM {target}").json()["rows"] == [[2]]
        grant(False)
        tick()
        failed = client.get(P, headers=owner).json()[0]
        assert failed["status"] == "failed" and not failed["next_run"]
        log = client.get(url + "/history", headers=owner).json()
        assert [r["trigger"] for r in log] == ["scheduled", "scheduled", "manual"]
        assert log[0]["phase"] == "checking access" and log[0]["error"]
        assert log[1]["rows"] == 1 and log[1]["duration_ms"] >= 0
        assert client.get(url + "/history", headers=other).json() == []
        assert client.get(P + "overview", headers=owner).json()["failed"] >= 1
        from app.modules.pipelines.service import heartbeat

        with Session(engine) as s:
            heartbeat(s)
        assert client.get(P + "overview", headers=owner).json()["online"]
        grant(True)
        assert client.post(url + "/run", headers=owner).json()["status"] == "succeeded"
        assert (
            client.get(url + "/history", headers=owner).json()[0]["trigger"] == "retry"
        )
        assert client.put(url, headers=other, json=body).status_code == 404
        edited = client.put(url, headers=owner, json={**body, "name": "Updated"}).json()
        assert edited["name"] == "Updated" and not edited["next_run"]
        assert execute(f"SELECT count(*) FROM {target}").json()["rows"] == [[3]]
        assert client.delete(url, headers=owner).status_code == 204
    finally:
        execute(f"DROP TABLE {target}")


def test_export_jsonl(client, normal_user_token_headers):
    h = normal_user_token_headers
    src = client.post(C, headers=h, json=_db_payload(name=str(uuid4()))).json()["id"]
    dest = client.post(
        C,
        headers=h,
        json={
            "driver": "s3",
            "name": str(uuid4()),
            "endpoint": "https://example.org",
            "access_key_id": "demo",
            "password": "sample",
        },
    ).json()["id"]
    job = client.post(
        P,
        headers=h,
        json={
            "source_id": src,
            "destination_id": dest,
            "name": "Export",
            "sql": "SELECT 42 AS id",
            "target": "reports/daily",
            "bucket": "exports",
        },
    ).json()
    with patch("app.modules.connectors.adapters.s3.S3Adapter.upload") as upload:
        result = client.post(P + job["id"] + "/run", headers=h).json()
        assert result["last_rows"] == 1
        assert result["last_output"].startswith("reports/daily/")
        upload.assert_called_once_with(
            "exports", result["last_output"], b'{"id": 42}\n'
        )
