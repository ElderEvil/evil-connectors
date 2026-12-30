from contextlib import closing
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest
from starlette.websockets import WebSocketDisconnect

from app.core.config import settings
from app.modules.connectors.adapters.base import ConnectionConfig
from app.modules.connectors.adapters.kafka import KafkaAdapter, OffsetExpired
from app.modules.events.schemas import Batch, Follow, Topic
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email

ROOT = settings.API_V1_STR + "/connectors/"
SELECTION = {"topic": "orders", "partition": 0}


@pytest.fixture
def connector(client, normal_user_token_headers):
    created = client.post(
        ROOT,
        headers=normal_user_token_headers,
        json={"name": str(uuid4()), "driver": "kafka", "endpoint": "broker:9092"},
    )
    assert created.is_success
    return ROOT + created.json()["id"]


def test_live_access(client, connector, normal_user_token_headers, db):
    owner = normal_user_token_headers
    path = connector + "/kafka/live"
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect(path, headers={"origin": "https://other.invalid"}),
    ):
        pass
    key = client.post(connector + "/keys", headers=owner, json={"name": "read"}).json()[
        "token"
    ]
    email = random_email()
    reader = authentication_token_from_email(client=client, db=db, email=email)
    token = reader["Authorization"].split()[1]
    uid = client.get(settings.API_V1_STR + "/users/me", headers=reader).json()["id"]
    with patch.object(KafkaAdapter, "follow") as follow:
        for auth in [key, token, "invalid"]:
            with client.websocket_connect(path) as ws:
                ws.send_text(auth)
                ws.send_json(SELECTION)
                with pytest.raises(WebSocketDisconnect) as error:
                    ws.receive_json()
                assert error.value.code == 1008
        follow.assert_not_called()
    grants = connector + "/grants"
    assert client.put(grants, headers=owner, json={"email": email}).is_success
    closed = []

    def frames(_self, _query):
        try:
            while True:
                yield Batch(next_offset="19", messages=[])
        finally:
            closed.append(True)

    with (
        patch.object(KafkaAdapter, "follow", frames),
        client.websocket_connect(path) as ws,
    ):
        ws.send_text(token)
        ws.send_json(SELECTION)
        assert ws.receive_json() == {"messages": [], "next_offset": "19"}
        assert client.delete(grants + "/" + uid, headers=owner).is_success
        ws.send_text("next")
        with pytest.raises(WebSocketDisconnect) as error:
            ws.receive_json()
        assert error.value.code == 1008
        assert closed == [True]


def test_live_protocol(client, connector, normal_user_token_headers):
    path = connector + "/kafka/live"
    token = normal_user_token_headers["Authorization"].split()[1]
    adapter = "app.modules.connectors.adapters.kafka.Consumer"
    with (
        patch.object(
            KafkaAdapter, "topics", return_value=[Topic(name="orders", partitions=[0])]
        ),
        patch(adapter) as make,
    ):
        c = make.return_value
        c.get_watermark_offsets.return_value = (10, 20)
        for body, code in [
            ({**SELECTION, "group": "other"}, 1008),
            ({**SELECTION, "offset": "-1"}, 1008),
            ({**SELECTION, "offset": "9"}, 4009),
            ({**SELECTION, "offset": "21"}, 4009),
        ]:
            with client.websocket_connect(path) as ws:
                ws.send_text(token)
                ws.send_json(body)
                with pytest.raises(WebSocketDisconnect) as error:
                    ws.receive_json()
                assert error.value.code == code
        c.assign.assert_not_called()
        with client.websocket_connect(path) as ws:
            ws.send_text(token)
            ws.send_json(SELECTION)
            assert ws.receive_json() == {"messages": [], "next_offset": "20"}
            ws.send_text("commit")
            with pytest.raises(WebSocketDisconnect) as error:
                ws.receive_json()
            assert error.value.code == 1008
        c.poll.assert_not_called()
        c.commit.assert_not_called()
        assert c.close.call_count == 3


def test_consumer_cursor_and_cleanup():
    adapter = KafkaAdapter(ConnectionConfig(endpoint="broker:9092"))
    high = 2**53 + 1
    with (
        patch.object(
            adapter, "topics", return_value=[Topic(name="orders", partitions=[0])]
        ),
        patch("app.modules.connectors.adapters.kafka.Consumer") as make,
    ):
        c = make.return_value
        c.get_watermark_offsets.return_value = (high - 5, high)

        def record(offset):
            msg = Mock()
            msg.offset.return_value = offset
            msg.key.return_value = None
            msg.value.return_value = b"hello"
            msg.timestamp.return_value = (1, 1234)
            msg.headers.return_value = None
            msg.error.return_value = None
            return msg

        c.poll.side_effect = [None, *[record(high + i) for i in range(21)], None]
        with closing(adapter.follow(Follow(**SELECTION))) as stream:
            assert next(stream).next_offset == str(high)
            assert c.assign.call_args.args[0][0].offset == high
            assert next(stream).messages == []
            first = next(stream)
            assert len(first.messages) == 20 and first.next_offset == str(high + 20)
            assert next(stream).messages[0].offset == str(high + 20)
        c.close.assert_called_once()
        with closing(
            adapter.follow(Follow(**SELECTION, offset=str(high - 3)))
        ) as stream:
            assert next(stream).next_offset == str(high - 3)
            assert c.assign.call_args.args[0][0].offset == high - 3
        assert not make.call_args.args[0]["enable.auto.commit"]
        assert not make.call_args.args[0]["enable.auto.offset.store"]
        c.commit.assert_not_called()
        c.subscribe.assert_not_called()
        with pytest.raises(OffsetExpired):
            next(adapter.follow(Follow(**SELECTION, offset="0")))
