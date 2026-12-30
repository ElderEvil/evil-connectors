import os
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest
from evillab_kit import InvalidInput

from app.core.config import settings
from app.modules.connectors.adapters.base import ConnectionConfig
from app.modules.connectors.adapters.kafka import KafkaAdapter
from app.modules.events.schemas import Browse, GroupPartition, Topic
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email

ROOT = settings.API_V1_STR + "/connectors/"
BROKERS = "one:9092,two:9093"


def test_kafka_access(client, db, normal_user_token_headers):
    h = normal_user_token_headers
    data = {
        "driver": "kafka",
        "name": str(uuid4()),
        "endpoint": BROKERS,
        "sslmode": "SCRAM-SHA-512",
        "username": "reader",
        "password": "private-token",
    }
    for change in [
        {"endpoint": "u:p@one:9092"},
        {"endpoint": "one:65536"},
        {"endpoint": "one:9092,"},
        {"sslmode": "disable"},
        {"sslmode": "insecure"},
        {"password": None},
        {"username": None},
    ]:
        assert client.post(ROOT, headers=h, json={**data, **change}).status_code == 422
    created = client.post(ROOT, headers=h, json=data)
    assert created.is_success and "private-token" not in created.text
    saved = created.json()
    assert saved["has_password"] and not saved["assistant_enabled"]
    base = ROOT + saved["id"]
    path = base + "/kafka"
    for change in [
        {"endpoint": "other:9092"},
        {"sslmode": "PLAIN"},
        {"username": "other"},
        {"driver": "postgres"},
    ]:
        assert client.put(base, headers=h, json=change).status_code == 422
    for route in ["/query", "/execute"]:
        assert (
            client.post(base + route, headers=h, json={"sql": "SELECT 1"}).status_code
            == 422
        )
    other = random_email()
    reader = authentication_token_from_email(client=client, db=db, email=other)
    assert client.get(path + "/topics", headers=reader).status_code == 403
    assert client.put(base + "/grants", headers=h, json={"email": other}).is_success
    token = client.post(base + "/keys", headers=h, json={"name": "read"}).json()[
        "token"
    ]
    key = {"Authorization": "Bearer " + token}
    selection = {"topic": "orders", "partition": 0}
    with (
        patch("app.modules.connectors.adapters.kafka.AdminClient") as admin,
        patch("app.modules.connectors.adapters.kafka.Consumer") as consumer,
    ):
        topic = Mock(error=None, partitions={0: Mock()})
        broker = admin.return_value
        broker.list_topics.return_value.topics = {"orders": topic, "__internal": topic}
        r = client.get(path + "/topics", headers=reader)
        assert r.json() == [{"name": "orders", "partitions": [0]}]
        assert r.headers["Cache-Control"] == "no-store"
        options = admin.call_args.args[0]
        assert (
            options["security.protocol"] == "sasl_ssl"
            and options["sasl.password"] == data["password"]
        )
        assert not options["allow.auto.create.topics"]
        c = consumer.return_value
        c.get_watermark_offsets.return_value = (11, 15)
        msg = Mock()
        msg.error.return_value = None
        msg.offset.return_value = 11
        msg.key.return_value = b"order"
        msg.timestamp.return_value = (1, 12345)
        msg.headers.return_value = [("a", None), ("a", b"\xff")]
        msg.value.return_value = b"a" * 20000
        c.poll.return_value = msg
        r = client.get(
            path + "/messages",
            headers=key,
            params={**selection, "start": "earliest", "limit": 1},
        )
        assert r.json()["next_offset"] == "12"
        event = r.json()["messages"][0]
        assert event["truncated"] and len(event["value"]) == 16384
        assert event["headers"] == [["a", None], ["a", "base64:/w=="]]
        assert not consumer.call_args.args[0]["enable.auto.commit"]
        assert not consumer.call_args.args[0]["enable.auto.offset.store"]
        c.commit.assert_not_called()
        c.subscribe.assert_not_called()
        c.close.assert_called_once()
        for change in [
            {"start": "9"},
            {"limit": 51},
            {"topic": "__internal"},
            {"partition": 3},
        ]:
            assert (
                client.get(
                    path + "/messages", headers=key, params={**selection, **change}
                ).status_code
                == 422
            )
        broker.list_consumer_groups.return_value.result.return_value = Mock(
            errors=[], valid=[Mock(group_id="sales")]
        )
        assert client.get(path + "/groups", headers=key).json() == ["sales"]
        future = Mock()
        broker.list_consumer_group_offsets.return_value = {"sales": future}
        future.result.return_value.topic_partitions = [Mock(offset=12, error=None)]
        assert client.get(
            path + "/lag", headers=key, params={**selection, "group": "sales"}
        ).json() == {"committed": "12", "end": "15", "lag": "3"}
        broker.list_topics.side_effect = TimeoutError("private-token")
        failed = client.post(ROOT + "test", headers=h, json=data)
        assert not failed.json()["ok"] and "private-token" not in failed.text


def test_kafka_offsets():
    adapter = KafkaAdapter(ConnectionConfig(endpoint=BROKERS))
    assert adapter.options["security.protocol"] == "ssl"
    low = 2**53 + 1
    with (
        patch.object(
            adapter, "topics", return_value=[Topic(name="orders", partitions=[1])]
        ),
        patch("app.modules.connectors.adapters.kafka.Consumer") as consumer,
    ):
        c = consumer.return_value
        c.get_watermark_offsets.return_value = (low, low + 30)
        request = Browse(topic="orders", partition=1)
        assert not adapter.messages(
            request.model_copy(update={"start": str(low + 30)})
        ).messages
        c.assign.assert_not_called()
        msg = Mock()
        msg.error.return_value = None
        msg.offset.return_value = low + 29
        msg.value.return_value = None
        msg.key.return_value = None
        msg.headers.return_value = None
        msg.timestamp.return_value = (0, -1)
        c.poll.return_value = msg
        result = adapter.messages(request)
        assert c.assign.call_args.args[0][0].offset == low + 10
        assert result.messages[0].value is None and result.messages[0].offset == str(
            low + 29
        )
        with pytest.raises(InvalidInput):
            adapter.messages(request.model_copy(update={"start": str(low - 1)}))


def test_redpanda_demo():
    if not (endpoint := os.getenv("EC_TEST_KAFKA")):
        pytest.skip("Requires local shop events demo")
    adapter = KafkaAdapter(ConnectionConfig(endpoint=endpoint, sslmode="disable"))
    assert adapter.test_connection().ok
    assert "warehouse-sync" in adapter.groups()
    query = GroupPartition(topic="shop.orders", partition=0, group="warehouse-sync")
    before = adapter.lag(query)
    page = adapter.messages(Browse(topic=query.topic, partition=0, start="earliest"))
    assert page.messages and page.messages[0].headers
    assert adapter.lag(query) == before
