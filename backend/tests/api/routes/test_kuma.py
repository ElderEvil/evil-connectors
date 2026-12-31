import logging
import socket
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from queue import Queue
from threading import Event, Thread
from time import monotonic, sleep
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import pytest
from evillab_kit import utcnow
from pydantic import HttpUrl
from sqlmodel import Session, text

from app.core.config import settings
from app.core.crypto import decrypt_secret
from app.core.db import engine
from app.models import User
from app.modules.mcp.schemas import Pipeline as MCPPipeline
from app.modules.pipelines.models import Pipeline, PipelineRun
from app.modules.pipelines.service import heartbeat, recover_interrupted, run_due
from tests.api.routes.test_connectors import _db_payload
from tests.api.routes.test_pipelines import C, P
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email

TOKEN = uuid4().hex
LINK = f"https://public.invalid/api/push/{TOKEN}?status=down&msg=ignore&ping=8"


@pytest.fixture(autouse=True)
def monitor(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    calls = Queue()
    release = Event()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            calls.put(urlsplit(self.path))
            if server.slow:
                release.wait(5)
            self.send_response(server.code)
            if server.code == 302:
                self.send_header("Location", "/redirected")
            self.end_headers()
            try:
                self.wfile.write(server.body)
            except BrokenPipeError:
                pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.calls, server.release = calls, release
        server.slow, server.code, server.body = False, 200, b'{"ok":true}'
        monkeypatch.setattr(
            settings,
            "UPTIME_KUMA_URL",
            HttpUrl(f"http://127.0.0.1:{server.server_port}"),
        )
        Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        yield server
        release.set()
        server.shutdown()
        assert calls.empty()
        assert TOKEN not in caplog.text


@pytest.fixture
def job(client, db):
    h = authentication_token_from_email(client=client, db=db, email=random_email())
    src, dst = [
        client.post(C, headers=h, json=_db_payload(name=uuid4().hex)).json()["id"]
        for _ in range(2)
    ]
    table = "kuma_" + uuid4().hex
    body = {
        "name": "Orders & Київ",
        "source_id": src,
        "destination_id": dst,
        "target": table,
        "sql": "SELECT 78 AS private_data",
        "interval_minutes": 5,
        "kuma_url": LINK,
    }
    with engine.begin() as conn:
        conn.execute(text(f"CREATE TABLE {table} (private_data int)"))
    r = client.post(P, headers=h, json=body)
    assert r.is_success and r.json()["kuma_enabled"] and TOKEN not in r.text
    pid = UUID(r.json()["id"])
    try:
        yield h, body, pid, P + str(pid)
    finally:
        with Session(engine) as clean:
            clean.delete(clean.get(Pipeline, pid))
            clean.commit()
        with engine.begin() as conn:
            conn.execute(text(f"DROP TABLE {table}"))


def check(monitor, status="up", outcome="Succeeded", token=TOKEN):
    call = monitor.calls.get(timeout=3)
    assert call.path == "/api/push/" + token
    assert parse_qs(call.query) == {
        "status": [status],
        "msg": [outcome + " · Orders & Київ"],
    }


def test_owner_and_secrecy(client, monitor, job, superuser_token_headers):
    h, body, pid, url = job
    with Session(engine) as s:
        item = s.get(Pipeline, pid)
        stored = item.kuma_token_encrypted
        assert stored not in item.model_dump_json()
        projection = MCPPipeline.model_validate(
            item, from_attributes=True
        ).model_dump_json()
        assert TOKEN not in projection and stored not in projection
        assert stored != TOKEN and decrypt_secret(stored) == TOKEN
    assert (
        client.put(
            url, headers=superuser_token_headers, json={**body, "kuma_url": None}
        ).status_code
        == 404
    )
    test = P + "kuma-test"
    for invalid in ({"kuma_url": LINK}, {**body, "kuma_url": [LINK]}):
        response = client.post(P, headers=h, json=invalid)
        assert response.status_code == 422 and TOKEN not in response.text
    assert (
        client.post(
            test, headers=superuser_token_headers, json={"pipeline_id": str(pid)}
        ).status_code
        == 404
    )
    for bad in (
        LINK.replace(TOKEN, TOKEN[:-1]),
        LINK.replace(TOKEN, "../" + TOKEN),
        LINK.replace(TOKEN, "%2f" + TOKEN),
        LINK.replace(TOKEN, "_" + TOKEN[1:]),
    ):
        r = client.put(url, headers=h, json={**body, "kuma_url": bad})
        assert r.status_code == 422 and TOKEN not in r.text
    r = client.post(url + "/run", headers=h)
    assert r.json()["status"] == "succeeded" and TOKEN not in r.text
    check(monitor)
    for endpoint in (P, url + "/history", P + "overview"):
        response = client.get(endpoint, headers=h)
        assert TOKEN not in response.text and stored not in response.text
    new = uuid4().hex
    assert client.put(
        url, headers=h, json={**body, "kuma_url": LINK.replace(TOKEN, new)}
    ).is_success
    body.pop("kuma_url")
    assert client.put(url, headers=h, json=body).json()["kuma_enabled"]
    for _ in range(3):
        assert client.post(test, headers=h, json={"pipeline_id": str(pid)}).json() == {
            "accepted": True
        }
        check(monitor, outcome="Test", token=new)
    assert (
        client.post(test, headers=h, json={"pipeline_id": str(pid)}).status_code == 429
    )
    assert not client.put(url, headers=h, json={**body, "kuma_url": None}).json()[
        "kuma_enabled"
    ]
    assert client.post(url + "/run", headers=h).is_success


def test_disabled(client, job, monkeypatch):
    h, body, _, url = job
    monkeypatch.setattr(settings, "UPTIME_KUMA_URL", None)
    assert not client.get(P + "overview", headers=h).json()["kuma_available"]
    assert client.put(url, headers=h, json=body).status_code == 422
    assert not client.post(url + "/run", headers=h).json()["kuma_enabled"]
    assert (
        client.post(
            P + "kuma-test", headers=h, json={"kuma_url": LINK, "name": "Test"}
        ).status_code
        == 422
    )


def test_failures(client, monitor, job):
    h, body, pid, url = job
    assert client.put(
        url, headers=h, json={**body, "target": "missing_" + uuid4().hex}
    ).is_success
    assert client.post(url + "/run", headers=h).json()["status"] == "failed"
    check(monitor, "down", "Failed")
    with Session(engine) as s:
        item = s.get(Pipeline, pid)
        item.status = "running"
        item.last_run = utcnow() - timedelta(hours=2)
        s.add(PipelineRun(pipeline_id=pid, started_at=item.last_run, trigger="manual"))
        s.commit()
        recover_interrupted(s)
        recover_interrupted(s)
        check(monitor, "down", "Failed")
        s.get(User, item.user_id).is_active = False
        item.next_run = utcnow() - timedelta(minutes=1)
        s.commit()
        assert run_due(s)
        check(monitor, "down", "Failed")


def test_stream_and_idle(client, monitor, job, monkeypatch):
    from app.modules.execution.service import ExecutionService

    h, body, pid, url = job
    src = client.post(
        C,
        headers=h,
        json={"driver": "kafka", "name": uuid4().hex, "endpoint": "broker:9092"},
    ).json()["id"]
    body.update(
        source_id=src,
        sql=None,
        interval_minutes=None,
        stream={"topic": "orders", "partition": 0},
    )
    assert client.put(url, headers=h, json=body).is_success
    monkeypatch.setattr(ExecutionService, "transfer_events", lambda *a, **kw: (0, "12"))
    assert client.post(url + "/run", headers=h).json()["status"] == "succeeded"
    check(monitor)
    with Session(engine) as s:
        s.get(Pipeline, pid).next_run = utcnow() - timedelta(seconds=1)
        s.commit()
        assert run_due(s)
        check(monitor)
    assert len(client.get(url + "/history", headers=h).json()) == 1


@pytest.mark.parametrize(
    ("code", "reply"),
    [(200, b'{"ok":false}'), (302, b'{"ok":true}'), (503, b"error"), (200, b"invalid")],
)
def test_rejection(client, monitor, job, code, reply):
    h, _, pid, url = job
    monitor.code, monitor.body = code, reply
    response = client.post(
        P + "kuma-test", headers=h, json={"name": "Orders & Київ", "kuma_url": LINK}
    )
    assert response.json() == {"accepted": False}
    check(monitor, outcome="Test")
    assert client.post(url + "/run", headers=h).json()["status"] == "succeeded"
    check(monitor)
    wait_failed(client, h, pid, True)
    monitor.code, monitor.body = 200, b'{"ok":true}'
    assert client.post(url + "/run", headers=h).is_success
    check(monitor)
    wait_failed(client, h, pid, False)


def wait_failed(client, h, pid, failed):
    end = monotonic() + 4
    while monotonic() < end:
        job = next(j for j in client.get(P, headers=h).json() if j["id"] == str(pid))
        if job["kuma_failed"] is failed:
            return
        sleep(0.03)
    pytest.fail("Delivery status did not settle")


def test_timeout(client, monitor, job):
    h, _, pid, _ = job
    monitor.slow = True
    with Session(engine) as s:
        item = s.get(Pipeline, pid)
        item.next_run = utcnow() - timedelta(minutes=1)
        s.commit()
        start = monotonic()
        assert run_due(s)
        check(monitor)
        assert not s.in_transaction()
        with Session(engine) as other:
            saved = other.get(Pipeline, pid, with_for_update={"nowait": True})
            assert saved.status == "succeeded" and saved.next_run
            heartbeat(other)
        assert monotonic() - start < 1.5
    wait_failed(client, h, pid, True)


def test_refused_connection(client, job, monkeypatch):
    h, _, pid, url = job
    # Reserve the address without listening so the TCP connection is refused.
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        monkeypatch.setattr(
            settings,
            "UPTIME_KUMA_URL",
            HttpUrl(f"http://127.0.0.1:{unused.getsockname()[1]}"),
        )
        assert client.post(url + "/run", headers=h).json()["status"] == "succeeded"
        wait_failed(client, h, pid, True)


def test_retry_recovers_once(client, job, monitor):
    h, _, pid, url = job
    with Session(engine) as s:
        item = s.get(Pipeline, pid)
        item.status = "running"
        item.last_run = utcnow() - timedelta(hours=2)
        s.add(
            PipelineRun(pipeline_id=pid, started_at=item.last_run, trigger="scheduled")
        )
        s.commit()
    assert client.post(url + "/run", headers=h).json()["status"] == "succeeded"
    statuses = [
        parse_qs(monitor.calls.get(timeout=3).query)["status"][0] for _ in range(2)
    ]
    assert sorted(statuses) == ["down", "up"]
    runs = client.get(url + "/history", headers=h).json()
    assert [r["status"] for r in runs] == ["succeeded", "failed"]
