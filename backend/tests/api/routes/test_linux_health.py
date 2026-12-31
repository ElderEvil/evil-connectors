import asyncio
import time
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx
import pytest

from app.modules.connectors.models import Connector
from tests.api.routes.test_kubernetes import ROOT, issue

URL = "https://metrics.example/linux-health.json"
SECRET = "collector-only-secret"
DATA = {
    "memory": 67.4,
    "swap": None,
    "load": 1.25,
    "cpus": 4,
    "disk": 73,
    "inodes": 12,
    "sync": "yes",
}


def body():
    return {
        "name": str(uuid4()),
        "driver": "linux_health",
        "endpoint": URL,
        "password": SECRET,
    }


def sample(**updates):
    return {"captured_at": int(time.time()), **DATA, **updates}


@pytest.fixture
def health_source(client, normal_user_token_headers):
    h = normal_user_token_headers
    created = client.post(ROOT, headers=h, json=body())
    assert created.is_success and SECRET not in created.text
    base = ROOT + created.json()["id"]
    auth, kid = issue(client, base, h)
    with patch("httpx.AsyncHTTPTransport.handle_async_request") as source:
        yield base, auth, kid, source
    client.delete(base, headers=h)


def test_scoped_health(client, health_source, normal_user_token_headers, db):
    base, auth, kid, source = health_source
    owner = normal_user_token_headers
    cid = base.split("/")[-1]
    stored = db.get(Connector, UUID(cid))
    assert stored.password_encrypted and SECRET not in stored.password_encrypted
    url = base + "/linux-health"
    assert client.get(url).status_code == 401
    write, _ = issue(client, base, owner, True)
    for denied in [owner, write]:
        assert client.get(url, headers=denied).status_code == 403
    other = ROOT + client.post(ROOT, headers=owner, json=body()).json()["id"]
    assert client.get(other + "/linux-health", headers=auth).status_code == 403
    client.delete(other, headers=owner)
    source.assert_not_called()
    source.return_value = httpx.Response(200, json=sample())
    response = client.get(url, headers=auth)
    assert response.status_code == 200
    assert response.json() == {
        "version": "linux_health/1",
        "connection_id": cid,
        **DATA,
    }
    assert (
        response.headers["cache-control"] == "no-store"
        and len(response.content) <= 8192
    )
    req = source.call_args.args[0]
    assert req.method == "GET" and str(req.url) == URL
    assert req.headers["Authorization"] == "Bearer " + SECRET
    assert client.delete(base + "/keys/" + kid, headers=owner).is_success
    assert client.get(url, headers=auth).status_code == 401
    source.assert_called_once()


def test_configuration_and_test(client, health_source, normal_user_token_headers):
    base, _, _, source = health_source
    h = normal_user_token_headers
    for url in [
        URL.replace("https", "http"),
        URL + "?x",
        URL + "#secret",
        URL.replace("metrics", "key@metrics"),
        URL.replace("metrics.example", "metrics.example:65536"),
        URL + "/other",
    ]:
        assert (
            client.post(ROOT, headers=h, json={**body(), "endpoint": url}).status_code
            == 422
        )
    assert (
        client.post(ROOT, headers=h, json={**body(), "password": ""}).status_code == 422
    )
    assert (
        client.put(
            base, headers=h, json={"endpoint": URL.replace("metrics", "other")}
        ).status_code
        == 422
    )
    source.assert_not_called()
    source.return_value = httpx.Response(200, json=sample())
    assert client.post(base + "/test", headers=h).json()["ok"]
    source.return_value = httpx.Response(200, json=sample(captured_at=0))
    assert not client.post(base + "/test", headers=h).json()["ok"]


def test_invalid_snapshots(client, health_source):
    base, auth, _, source = health_source
    for data in [
        sample(captured_at=10**350),
        sample(memory=101),
        sample(swap=-1),
        sample(load=-1),
        sample(cpus=0),
        sample(cpus=True),
        sample(inodes=1.5),
        sample(disk="1"),
        sample(sync="maybe"),
        sample(connection_id=str(uuid4())),
        sample(raw=SECRET),
        DATA,
    ]:
        source.return_value = httpx.Response(200, json=data)
        result = client.get(base + "/linux-health", headers=auth)
        assert result.status_code == 502 and SECRET not in result.text
        assert result.headers["cache-control"] == "no-store"
    for raw in [
        b"{",
        b"x" * 8193,
        httpx.Response(200, json=sample()).content.replace(b"67.4", b"NaN"),
    ]:
        source.return_value = httpx.Response(200, content=raw)
        assert client.get(base + "/linux-health", headers=auth).status_code == 502


def test_no_cached_or_redirected_health(client, health_source):
    base, auth, _, source = health_source
    url = base + "/linux-health"
    now = int(time.time())
    for data in [
        sample(captured_at=now - 121),
        sample(captured_at=now + 60),
        sample(**dict.fromkeys(DATA)),
    ]:
        source.return_value = httpx.Response(200, json=data)
        assert client.get(url, headers=auth).status_code == 503
    source.reset_mock()
    source.return_value = httpx.Response(
        302, headers={"location": "https://other.example/"}
    )
    assert client.get(url, headers=auth).status_code == 503
    source.assert_called_once()
    source.side_effect = httpx.ReadTimeout(SECRET)
    result = client.get(url, headers=auth)
    assert result.status_code == 503 and SECRET not in result.text


def test_total_deadline_cancels_slow_stream(client, health_source, monkeypatch):
    base, auth, _, source = health_source
    monkeypatch.setattr(
        "app.modules.connectors.adapters.linux_health.FETCH_TIMEOUT", 0.3
    )
    chunks = []

    class Trickle(httpx.AsyncByteStream):
        closed = False

        async def __aiter__(self):
            for _ in range(30):
                chunks.append(1)
                yield b" "
                await asyncio.sleep(0.04)
            yield httpx.Response(200, json=sample()).content

        async def aclose(self):
            self.closed = True

    stream = Trickle()
    source.return_value = httpx.Response(200, stream=stream)
    result = client.get(base + "/linux-health", headers=auth)
    assert result.status_code == 503
    assert result.headers["cache-control"] == "no-store"
    assert 1 < len(chunks) < 30
    assert stream.closed
