from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from sqlmodel import Session, select

from app.core.config import settings
from app.core.db import engine
from app.modules.execution.service import ExecutionService
from app.modules.pipelines.models import Pipeline, PipelineRun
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

    url = P + job["id"]
    body = {**job, "sql": "SELECT 42 AS id", "watermark_column": "id"}
    assert (
        client.put(url, headers=h, json={**body, "upsert_key": "id"}).status_code == 422
    )
    assert client.put(url, headers=h, json=body).is_success
    with patch("app.modules.connectors.adapters.s3.S3Adapter.upload") as upload:
        assert client.post(url + "/run", headers=h).json()["watermark"] == "42"
        empty = client.post(url + "/run", headers=h).json()
        assert empty["last_rows"] == 0 and empty["last_output"] is None
        upload.assert_called_once()


def test_incremental_upsert_and_retry(client, normal_user_token_headers):
    h = normal_user_token_headers
    cid = client.post(C, headers=h, json=_db_payload(name=str(uuid4()))).json()["id"]
    target = "sync_" + uuid4().hex
    source = "events_" + uuid4().hex

    def execute(sql):
        res = client.post(C + cid + "/execute", headers=h, json={"sql": sql})
        assert res.is_success, res.text
        return res.json()["rows"]

    body = {
        "source_id": cid,
        "destination_id": cid,
        "name": "Changes",
        "sql": f"SELECT seq, id, label FROM {source} WHERE label LIKE '%ok%'",
        "watermark_column": "seq",
        "upsert_key": "id",
        "target": target,
        "interval_minutes": 5,
    }
    for field in ("upsert_key", "watermark_column"):
        assert (
            client.post(P, headers=h, json={**body, field: 'id" OR true'}).status_code
            == 422
        )
    execute(f"CREATE TABLE {source}(seq bigint,id int,label text)")
    try:
        execute(f"INSERT INTO {source} VALUES (0,1,'ok'),(-1,2,'ok')")
        execute(f"CREATE TABLE {target}(seq bigint,id int primary key,label text)")
        created = client.post(P, headers=h, json=body)
        assert created.status_code == 201, created.text
        url = P + created.json()["id"]

        def run():
            return client.post(url + "/run", headers=h).json()

        assert run()["watermark"] == "0"
        empty = run()
        assert empty["watermark"] == "0" and empty["last_rows"] == 0
        assert (
            client.put(url, headers=h, json={**body, "name": "Renamed"}).json()[
                "watermark"
            ]
            == "0"
        )
        execute(f"INSERT INTO {source} VALUES (9007199254740993,1,'ok updated')")
        execute(f"ALTER TABLE {target} RENAME COLUMN label TO old_label")
        failed = run()
        assert failed["status"] == "failed" and failed["watermark"] == "0"
        execute(f"ALTER TABLE {target} RENAME COLUMN old_label TO label")
        retried = run()
        assert retried["watermark"] == "9007199254740993" and retried["last_rows"] == 1
        assert execute(f"SELECT id,label FROM {target} ORDER BY id") == [
            [1, "ok updated"],
            [2, "ok"],
        ]
        log = client.get(url + "/history", headers=h).json()
        assert (
            log[0]["watermark"] == retried["watermark"] and log[1]["watermark"] == "0"
        )
        assert client.put(url + "/schedule?enabled=true", headers=h).json()["next_run"]
        reset = client.post(url + "/reset-watermark", headers=h).json()
        assert reset["watermark"] is None and not reset["next_run"]
        assert run()["last_rows"] == 3
        assert client.put(url + "/schedule?enabled=true", headers=h).is_success
        with Session(engine) as session:
            pipeline = session.get(Pipeline, UUID(created.json()["id"]))
            pipeline.next_run = datetime.now(UTC) - timedelta(seconds=1)
            session.commit()
            assert run_due(session)
            session.refresh(pipeline)
            assert (
                pipeline.watermark == "9007199254740993"
                and pipeline.last_rows == 0
                and pipeline.next_run
            )

        changed = client.put(
            url, headers=h, json={**body, "sql": body["sql"] + " AND id=1"}
        ).json()
        assert changed["watermark"] is None
    finally:
        execute(f"DROP TABLE IF EXISTS {target}")
        execute(f"DROP TABLE {source}")


def test_incremental_boundary(client, normal_user_token_headers):
    h = normal_user_token_headers
    cid = client.post(C, headers=h, json=_db_payload(name=str(uuid4()))).json()["id"]
    target = "sync_" + uuid4().hex

    def execute(sql):
        res = client.post(C + cid + "/execute", headers=h, json={"sql": sql})
        assert res.is_success
        return res.json()["rows"]

    body = {
        "source_id": cid,
        "destination_id": cid,
        "name": "Backfill",
        "watermark_column": "id",
        "target": target,
    }

    def job(sql):
        pid = client.post(P, headers=h, json={**body, "sql": sql}).json()["id"]
        return lambda: client.post(P + pid + "/run", headers=h).json()

    execute(f"CREATE TABLE {target} (id bigint)")
    try:
        for sql in (
            "SELECT generate_series(1,1000) AS id UNION ALL SELECT 1000",
            "SELECT NULL::int AS id",
            "SELECT '42' AS id",
        ):
            failed = job(sql)()
            assert failed["status"] == "failed" and failed["watermark"] is None
            assert "unique" in failed["last_error"]
        assert execute(f"SELECT count(*) FROM {target}") == [[0]]
        run = job("SELECT generate_series(1,1002) AS id")
        assert run()["watermark"] == "1000"
        assert run()["last_rows"] == 2
        assert run()["last_rows"] == 0
        assert execute(f"SELECT count(distinct id), count(*) FROM {target}") == [
            [1002, 1002]
        ]
    finally:
        execute(f"DROP TABLE {target}")


@pytest.fixture
def append_job(client, normal_user_token_headers):
    h = normal_user_token_headers
    cid = client.post(C, headers=h, json=_db_payload(name=str(uuid4()))).json()["id"]
    target = "resume_" + uuid4().hex

    def execute(sql):
        res = client.post(C + cid + "/execute", headers=h, json={"sql": sql})
        assert res.is_success, res.text
        return res.json()["rows"]

    execute(f"CREATE TABLE {target} (id int)")
    job = client.post(
        P,
        headers=h,
        json={
            "source_id": cid,
            "destination_id": cid,
            "name": "Interrupted",
            "sql": "SELECT 1 AS id",
            "target": target,
            "interval_minutes": 5,
        },
    ).json()
    pid = UUID(job["id"])
    yield pid, lambda: execute(f"SELECT count(*) FROM {target}")[0][0]
    client.delete(P + str(pid), headers=h)
    execute(f"DROP TABLE {target}")


def abandon(pid, age):
    """Leave the state a killed worker commits before reading the source."""
    started = datetime.now(UTC) - age
    with Session(engine) as session:
        job = session.get(Pipeline, pid)
        job.status, job.last_run, job.next_run = "running", started, None
        session.add(
            PipelineRun(
                pipeline_id=pid,
                started_at=started,
                trigger="scheduled",
                phase="writing destination",
            )
        )
        session.commit()


@pytest.mark.parametrize("entry", ["worker", "list", "run", "delete"])
def test_interrupted_run_can_be_retried(
    client, normal_user_token_headers, append_job, entry
):
    h = normal_user_token_headers
    pid, count = append_job
    url = P + str(pid)
    abandon(pid, timedelta(minutes=61))
    if entry == "delete":
        assert client.delete(url, headers=h).status_code == 204
        return
    if entry == "worker":
        with Session(engine) as session:
            run_due(session)
        with Session(engine) as session:
            assert session.get(Pipeline, pid).status == "failed"
    if entry != "run":
        job = next(j for j in client.get(P, headers=h).json() if j["id"] == str(pid))
        assert job["status"] == "failed" and not job["next_run"]
        assert "Inspect the destination" in job["last_error"]
    # An append may already have landed, so recovery never repeats it unasked.
    assert count() == 0
    assert client.post(url + "/run", headers=h).json()["status"] == "succeeded"
    assert count() == 1
    latest, interrupted = client.get(url + "/history", headers=h).json()
    assert latest["trigger"] == "retry" and latest["status"] == "succeeded"
    assert interrupted["status"] == "failed" and interrupted["error"]
    assert interrupted["phase"] == "writing destination"


def test_active_run_is_not_interrupted(client, normal_user_token_headers, append_job):
    h = normal_user_token_headers
    pid, count = append_job
    url = P + str(pid)
    abandon(pid, timedelta(minutes=59))
    with Session(engine) as session:
        run_due(session)
    assert client.get(P, headers=h).json()[0]["status"] == "running"
    assert client.post(url + "/run", headers=h).status_code == 422
    assert client.delete(url, headers=h).status_code == 422
    assert count() == 0
    abandon(pid, timedelta(minutes=61))


@pytest.mark.parametrize("retried", [False, True])
@pytest.mark.parametrize("stage", ["before", "after"])
def test_late_worker_cannot_overwrite_recovery(
    client, normal_user_token_headers, append_job, stage, retried
):
    """A run that outlives its reservation must neither write nor record a result."""
    h = normal_user_token_headers
    pid, count = append_job
    url = P + str(pid)
    transfer = ExecutionService.transfer

    def expire():
        with Session(engine) as session:
            job = session.get(Pipeline, pid)
            run = session.exec(
                select(PipelineRun).where(PipelineRun.pipeline_id == pid)
            ).one()
            job.last_run = run.started_at = job.last_run - timedelta(hours=2)
            session.commit()
        assert client.get(P, headers=h).json()[0]["status"] == "failed"
        if retried:
            with patch.object(ExecutionService, "transfer", transfer):
                assert client.post(url + "/run", headers=h).is_success

    def slow(self, *args, before_write, **kwargs):
        def write():
            if stage == "before":
                expire()
            before_write()

        result = transfer(self, *args, before_write=write, **kwargs)
        if stage == "after":
            expire()
        return result

    with patch.object(ExecutionService, "transfer", slow):
        late = client.post(url + "/run", headers=h)
    assert late.status_code == 409, late.text
    assert count() == retried + (stage == "after")
    job = client.get(P, headers=h).json()[0]
    assert job["status"] == ("succeeded" if retried else "failed")
    runs = client.get(url + "/history", headers=h).json()
    assert [r["status"] for r in runs] == ["succeeded"] * retried + ["failed"]
