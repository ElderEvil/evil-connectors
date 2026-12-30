from uuid import uuid4

import pytest
from starlette.websockets import WebSocketDisconnect

from app.core.config import settings
from tests.api.routes.test_connectors import _db_payload
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email

ROOT = settings.API_V1_STR
LIVE = ROOT + "/live"


def test_socket_access(client, db, normal_user_token_headers):
    h = normal_user_token_headers
    token = h["Authorization"].split()[1]
    for bad in ["", "bad", "ec_key"]:
        with pytest.raises(WebSocketDisconnect), client.websocket_connect(LIVE) as ws:
            ws.send_text(bad)
            ws.receive_json()
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect(LIVE, headers={"origin": "https://other.invalid"}),
    ):
        pass
    with client.websocket_connect(LIVE) as ws:
        ws.send_text(token)
        assert "pipelines" in ws.receive_json()
        ws.send_text("execute")
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
    email = random_email()
    other = authentication_token_from_email(client=client, db=db, email=email)
    uid = client.get(ROOT + "/users/me", headers=other).json()["id"]
    cid = client.post(
        ROOT + "/connectors/", headers=h, json=_db_payload(name=str(uuid4()))
    ).json()["id"]
    grants = ROOT + "/connectors/" + cid + "/grants"
    assert client.put(grants, headers=h, json={"email": email}).is_success
    with client.websocket_connect(LIVE + "?connector_id=" + cid) as ws:
        ws.send_text(other["Authorization"].split()[1])
        assert ws.receive_json() == {"queries": []}
        assert client.delete(grants + "/" + uid, headers=h).is_success
        ws.send_text("next")
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()


def test_inflight_query_and_reconnect(client, normal_user_token_headers):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from unittest.mock import patch

    from app.modules.connectors.schemas import QueryResult

    h = normal_user_token_headers
    cid = client.post(
        ROOT + "/connectors/", headers=h, json=_db_payload(name=str(uuid4()))
    ).json()["id"]
    started, release = Event(), Event()

    def blocked(*_args, **_kwargs):
        started.set()
        assert release.wait(10)
        return QueryResult(columns=["private"], rows=[], row_count=0, duration_ms=20)

    def read():
        with client.websocket_connect(LIVE + "?connector_id=" + cid) as ws:
            ws.send_text(h["Authorization"].split()[1])
            return ws.receive_json()["queries"]

    with (
        patch(
            "app.modules.connectors.adapters.postgres.PostgresAdapter.execute_query",
            side_effect=blocked,
        ) as run,
        ThreadPoolExecutor(1) as pool,
    ):
        request = pool.submit(
            client.post,
            ROOT + "/connectors/" + cid + "/query",
            headers=h,
            json={"sql": "SELECT 'private'"},
        )
        try:
            assert started.wait(5)
            for _ in range(2):
                active = read()
                assert len(active) == 1 and set(active[0]) == {"write", "seconds"}
        finally:
            release.set()
        assert request.result().is_success
        run.assert_called_once()
        assert read() == []
