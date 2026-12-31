import json
import ssl
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx
import pytest

from app.core.config import settings
from app.modules.connectors.adapters import kubernetes
from app.modules.connectors.models import Connector

ROOT = settings.API_V1_STR + "/connectors/"
URL = "https://cluster.example:6443/api/v1/namespaces/audit/configmaps/report"
HEADER = "PROVIDER;ACCOUNT_UID;CHECK_ID;CHECK_TITLE;STATUS;SEVERITY;RESOURCE_UID;STATUS_EXTENDED\r\n"
ROW = 'kubernetes;hetzner;check_1;Check title;PASS;high;pod-a;"hello; world"\r\n'
CSV = HEADER + ROW
TOKEN = "private-" + "t" * 1920


def resource(report=CSV):
    return {
        "apiVersion": "v1",
        "kind": "ConfigMap",
        "metadata": {"namespace": "audit", "name": "report"},
        "data": {"prowler.csv": report, "other": "private"},
    }


def config_map(payload):
    return httpx.Response(200, stream=httpx.ByteStream(json.dumps(payload).encode()))


def body(url=URL):
    return {
        "driver": "kubernetes",
        "name": str(uuid4()),
        "endpoint": url,
        "password": TOKEN,
    }


def issue(client, base, owner, write=False):
    key = client.post(
        base + "/keys", headers=owner, json={"name": "report", "can_write": write}
    ).json()
    return {"Authorization": "Bearer " + key["token"]}, key["id"]


@pytest.fixture
def report_source(client, normal_user_token_headers):
    owner = normal_user_token_headers
    created = client.post(ROOT, headers=owner, json=body())
    assert created.is_success and TOKEN not in created.text
    base = ROOT + created.json()["id"]
    auth, kid = issue(client, base, owner)
    with patch("httpx.AsyncHTTPTransport.handle_async_request") as transport:
        yield base, auth, kid, transport
    client.delete(base, headers=owner)


def test_kubernetes_connection(client, normal_user_token_headers, report_source, db):
    owner = normal_user_token_headers
    base, auth, kid, transport = report_source
    for url in [
        URL.replace("https", "http"),
        URL + "?other",
        URL.replace("configmaps", "secrets"),
        URL + "/more",
        URL.replace("audit", ".."),
        URL.replace("audit", "%2e%2e"),
    ]:
        assert client.post(ROOT, headers=owner, json=body(url)).status_code == 422
    assert (
        client.put(base, headers=owner, json={"endpoint": URL + "2"}).status_code == 422
    )
    stored = db.get(Connector, UUID(base.split("/")[-1]))
    assert stored.password_encrypted and TOKEN not in stored.password_encrypted
    other = ROOT + client.post(ROOT, headers=owner, json=body()).json()["id"]
    write, _ = issue(client, base, owner, True)
    assert client.get(base + "/prowler").status_code == 401
    for denied in (owner, write):
        assert client.get(base + "/prowler", headers=denied).status_code == 403
    assert client.get(other + "/prowler", headers=auth).status_code == 403
    assert (
        client.post(base + "/keys", headers=auth, json={"name": "other"}).status_code
        == 403
    )
    assert client.put(base, headers=auth, json={"name": "other"}).status_code == 403
    transport.assert_not_called()
    transport.return_value = config_map(resource())
    response = client.get(base + "/prowler", headers=auth)
    assert response.status_code == 200 and response.content == CSV.encode()
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert response.headers["cache-control"] == "no-store"
    request = transport.call_args.args[0]
    assert str(request.url) == URL and request.method == "GET"
    assert request.headers["Authorization"] == "Bearer " + TOKEN
    assert client.delete(base + "/keys/" + kid, headers=owner).is_success
    assert client.get(base + "/prowler", headers=auth).status_code == 401
    transport.assert_called_once()
    client.delete(other, headers=owner)


def test_malformed_report(client, report_source):
    base, auth, _, transport = report_source
    for payload in [
        None,
        [],
        {},
        resource() | {"kind": "Secret"},
        resource() | {"metadata": {"name": "other", "namespace": "audit"}},
        resource() | {"data": {}},
        *[
            resource(text)
            for text in [
                None,
                1,
                "",
                HEADER,
                CSV.replace(";", ","),
                CSV.replace("STATUS_EXTENDED", "CHECK_ID"),
                CSV.replace("kubernetes", "aws"),
                CSV.replace("hetzner", ""),
                CSV + ROW.replace("hetzner", "other"),
                CSV.replace("check_1", ""),
                CSV.replace("PASS", "unknown"),
                CSV.replace("PASS", "MANUAL"),
                CSV.replace("RESOURCE_UID", "OTHER"),
                CSV.replace("CHECK_TITLE", "OTHER"),
                CSV.replace("SEVERITY", "OTHER"),
                CSV.replace("PASS", "FAIL").replace("high", "invalid"),
                CSV.replace("PASS", "FAIL").replace("Check title", ""),
                (CSV + ROW).replace("PASS", "FAIL"),
                CSV.replace("hetzner", "a" * 120),
                CSV + "broken",
                CSV + 'kubernetes;x;c;PASS;"unfinished',
                CSV + "\0",
            ]
        ],
    ]:
        transport.return_value = config_map(payload)
        response = client.get(base + "/prowler", headers=auth)
        assert response.status_code == 502 and "private" not in response.text


def test_importable_failures(client, report_source):
    base, auth, _, transport = report_source
    csv = CSV + ROW.replace("PASS", "FAIL").replace("high", "HIGH")
    transport.return_value = config_map(resource(csv))
    assert client.get(base + "/prowler", headers=auth).content == csv.encode()


def test_report_byte_limit(client, report_source):
    base, auth, _, transport = report_source
    prefix = HEADER + "kubernetes;cluster;id;Title;PASS;low;pod;"
    report = (
        prefix + ("a" * 65535 + "\n" + "kubernetes;cluster;id;Title;PASS;low;pod;") * 15
    )
    report += "a" * (kubernetes.MAX_REPORT - len(report) - 2) + "é"
    transport.return_value = config_map(resource(report))
    assert client.get(base + "/prowler", headers=auth).content == report.encode()
    transport.return_value = config_map(resource(report + "a"))
    assert client.get(base + "/prowler", headers=auth).status_code == 413
    transport.return_value = httpx.Response(
        200, stream=httpx.ByteStream(b"x" * (kubernetes.MAX_ENVELOPE + 1))
    )
    assert client.get(base + "/prowler", headers=auth).status_code == 413


def test_unavailable(client, normal_user_token_headers, report_source):
    base, auth, _, transport = report_source
    transport.side_effect = [
        httpx.Response(206),
        httpx.Response(302, headers={"Location": "https://elsewhere.example"}),
        httpx.Response(403),
        httpx.Response(404),
        httpx.Response(500),
        httpx.ReadTimeout(TOKEN),
        httpx.ConnectError(TOKEN),
    ]
    for _ in range(7):
        response = client.get(base + "/prowler", headers=auth)
        assert response.status_code == 503 and "private" not in response.text
    assert transport.call_count == 7
    transport.side_effect = None
    transport.return_value = httpx.Response(200, headers={"Content-Encoding": "gzip"})
    assert client.get(base + "/prowler", headers=auth).status_code == 502
    transport.return_value = httpx.Response(200, stream=httpx.ByteStream(b"not json"))
    assert not client.post(
        ROOT + "test", headers=normal_user_token_headers, json=body()
    ).json()["ok"]


def test_projected_credentials(
    client, normal_user_token_headers, monkeypatch, tmp_path
):
    url = URL.replace("cluster.example:6443", "kubernetes.default.svc")
    owner = normal_user_token_headers
    base = ROOT + client.post(ROOT, headers=owner, json=body(url)).json()["id"]
    auth, _ = issue(client, base, owner)
    monkeypatch.setattr(settings, "PROWLER_CONNECTION_ID", UUID(base.split("/")[-1]))
    monkeypatch.setattr(settings, "PROWLER_CONFIGMAP_URL", url)
    monkeypatch.setattr(kubernetes, "SERVICE_ACCOUNT", tmp_path)
    with (
        patch("httpx.AsyncHTTPTransport.handle_async_request") as transport,
        patch(
            "ssl.create_default_context", return_value=ssl.create_default_context()
        ) as context,
    ):
        assert client.get(base + "/prowler", headers=auth).status_code == 503
        transport.assert_not_called()
        for token in ("rotated", "renewed"):
            (tmp_path / "token").write_text(token)
            transport.return_value = config_map(resource())
            assert client.get(base + "/prowler", headers=auth).text == CSV
            assert (
                transport.call_args.args[0].headers["Authorization"]
                == "Bearer " + token
            )
        monkeypatch.setattr(settings, "PROWLER_CONFIGMAP_URL", url + "2")
        assert client.get(base + "/prowler", headers=auth).status_code == 422
        assert transport.call_count == 2
        context.assert_called_with(cafile=str(tmp_path / "ca.crt"))
    client.delete(base, headers=owner)


def test_private_provisioning(client, db, monkeypatch):
    from app.modules.connectors.prowler_admin import provision
    from app.modules.permissions.schemas import KeyRequest

    cid = uuid4()
    monkeypatch.setattr(settings, "PROWLER_CONNECTION_ID", cid)
    monkeypatch.setattr(
        settings,
        "PROWLER_CONFIGMAP_URL",
        "https://kubernetes.default.svc/api/v1/namespaces/posture/configmaps/prowler-report",
    )
    service, actual = provision(db)
    assert actual == cid and provision(db)[1] == cid
    assert db.get(Connector, cid).password_encrypted is None
    access = service.access(cid)
    key = access.issue(KeyRequest(name="report"))
    assert not key.can_write
    headers = {"Authorization": "Bearer " + key.token}
    url = ROOT + str(cid) + "/prowler"
    with patch.object(
        kubernetes.KubernetesAdapter, "report", return_value=CSV
    ) as report:
        assert client.get(url, headers=headers).text == CSV
        access.revoke_key(key.id)
        assert client.get(url, headers=headers).status_code == 401
        report.assert_called_once()
    service.delete_connector(cid)
    with pytest.raises(ValueError):
        provision(db)
