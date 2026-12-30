from datetime import UTC, datetime, timedelta
from unittest.mock import Mock, patch
from uuid import UUID, uuid4

import pytest
from sqlmodel import Session

from app.core.config import settings
from app.core.db import engine
from app.modules.connectors.adapters.base import ConnectionConfig
from app.modules.connectors.adapters.kafka import (
    InvalidRecord,
    KafkaAdapter,
    OffsetExpired,
)
from app.modules.connectors.adapters.postgres import PostgresAdapter
from app.modules.events.schemas import Partition, Topic
from app.modules.pipelines.models import Pipeline
from app.modules.pipelines.service import run_due
from tests.api.routes.test_connectors import _db_payload
from tests.api.routes.test_pipelines import C, P


def record(offset, payload=b"hello"):
    msg = Mock()
    msg.error.return_value = None
    msg.offset.return_value = offset
    msg.timestamp.return_value = (1, 123)
    msg.key.return_value = b"order"
    msg.headers.return_value = [("a", b"one"), ("a", None)]
    msg.value.return_value = payload
    return msg


def test_full_records_and_retention():
    adapter = KafkaAdapter(ConnectionConfig(endpoint="broker:9092"))
    source = uuid4()
    part = Partition(topic="orders", partition=1)
    with (
        patch.object(
            adapter, "topics", return_value=[Topic(name="orders", partitions=[1])]
        ),
        patch("app.modules.connectors.adapters.kafka.Consumer") as make,
    ):
        c = make.return_value
        c.get_watermark_offsets.return_value = (5, 10)
        c.poll.side_effect = [
            record(5, b"x" * 20000),
            record(8, None),
            record(9, b"\xff"),
        ]
        rows, cursor = adapter.read_batch(source, part, "earliest", 2)
        assert rows.rows[0][-1] == "x" * 20000
        assert rows.rows[1][-1] is None and cursor == "9"
        assert rows.rows[0][0] == f"{source}:orders:1:5"
        assert rows.rows[0][-2] == '[["a", "one"], ["a", null]]'
        with pytest.raises(InvalidRecord):
            adapter.read_batch(source, part, cursor, 1)
        with pytest.raises(OffsetExpired):
            adapter.read_batch(source, part, "4", 1)
        rows, cursor = adapter.read_batch(source, part, "latest", 5)
        assert not rows.rows and cursor == "10"
        c.commit.assert_not_called()


def test_stream_worker(client, normal_user_token_headers):
    h = normal_user_token_headers
    src = client.post(
        C,
        headers=h,
        json={"driver": "kafka", "name": str(uuid4()), "endpoint": "broker:9092"},
    ).json()["id"]
    dest = client.post(C, headers=h, json=_db_payload(name=str(uuid4()))).json()["id"]
    table = "events_" + uuid4().hex
    body = {
        "name": "Orders",
        "source_id": src,
        "destination_id": dest,
        "target": table,
        "stream": {"topic": "orders", "partition": 0, "batch_size": 2},
    }
    for change in [
        {"sql": "SELECT 1"},
        {"source_id": dest},
        {"destination_id": src},
        {"upsert_key": "payload"},
        {"interval_minutes": 5},
        {"stream": {**body["stream"], "batch_size": 501}},
    ]:
        assert client.post(P, headers=h, json={**body, **change}).status_code == 422

    def execute(sql):
        r = client.post(C + dest + "/execute", headers=h, json={"sql": sql})
        assert r.is_success, r.text
        return r.json()["rows"]

    execute(
        f"""CREATE TABLE {table} (event_id TEXT PRIMARY KEY,topic TEXT, partition_id INTEGER, message_offset BIGINT,timestamp_ms BIGINT, message_key TEXT,headers TEXT,payload TEXT)"""
    )
    try:
        resp = client.post(P, headers=h, json=body)
        assert resp.status_code == 201, resp.text
        url = P + resp.json()["id"]
        pid = UUID(resp.json()["id"])
        assert client.get(url + "/sql", headers=h).status_code == 422

        def current():
            return next(
                j for j in client.get(P, headers=h).json() if j["id"] == str(pid)
            )

        def due():
            with Session(engine) as session:
                item = session.get(Pipeline, pid)
                item.next_run = datetime.now(UTC) - timedelta(seconds=1)
                session.commit()
            with Session(engine) as session:
                assert run_due(session)

        class Crash(BaseException):
            pass

        real = PostgresAdapter.append_rows

        def interrupt(self, *args, **kwargs):
            real(self, *args, **kwargs)
            with Session(engine) as other:
                assert not run_due(other)
            raise Crash()

        with (
            patch.object(
                KafkaAdapter,
                "topics",
                return_value=[Topic(name="orders", partitions=[0])],
            ),
            patch("app.modules.connectors.adapters.kafka.Consumer") as make,
        ):
            c = make.return_value
            c.get_watermark_offsets.return_value = (0, 3)
            c.poll.side_effect = [
                record(0),
                record(1),
                record(0),
                record(1),
                record(2),
                record(2),
            ]
            assert client.put(url + "/schedule?enabled=true", headers=h).json()[
                "next_run"
            ]
            with (
                patch.object(PostgresAdapter, "append_rows", interrupt),
                pytest.raises(Crash),
                Session(engine) as worker,
            ):
                run_due(worker)
            assert current()["next_offset"] is None
            assert execute(f"SELECT count(*) FROM {table}") == [[2]]
            with Session(engine) as worker:
                assert run_due(worker)
            assert current()["next_offset"] == "2"
            assert execute(f"SELECT count(*) FROM {table}") == [[2]]
            with patch.object(
                PostgresAdapter, "append_rows", side_effect=RuntimeError("secret")
            ):
                due()
            failed = current()
            assert (
                failed["retry_count"] == 1
                and failed["next_run"]
                and failed["next_offset"] == "2"
            )
            assert "secret" not in failed["last_error"]
            due()
            assert current()["retry_count"] == 0 and current()["next_offset"] == "3"
            assert execute(f"SELECT count(*) FROM {table}") == [[3]]
            due()
            history = client.get(url + "/history", headers=h).json()
            assert len(history) == 3 and history[0]["trigger"] == "retry"
            assert history[0]["next_offset"] == "3"
            body["stream"]["batch_size"] = 3
            edited = client.put(url, headers=h, json=body).json()
            assert edited["next_offset"] == "3" and edited["next_run"] is None
            assert (
                client.post(url + "/reset-offset", headers=h).json()["next_offset"]
                is None
            )
            with patch.object(KafkaAdapter, "read_batch", side_effect=TimeoutError):
                assert client.put(url + "/schedule?enabled=true", headers=h).is_success
                for _ in range(4):
                    due()
                assert current()["next_run"] is None and current()["retry_count"] == 3
            assert client.delete(url, headers=h).is_success
    finally:
        execute(f"DROP TABLE {table}")


def test_revoked_stream_access(client, db, normal_user_token_headers):
    from tests.utils.user import authentication_token_from_email
    from tests.utils.utils import random_email

    owner = normal_user_token_headers
    email = random_email()
    reader = authentication_token_from_email(client=client, db=db, email=email)
    uid = client.get(settings.API_V1_STR + "/users/me", headers=reader).json()["id"]
    src = client.post(
        C,
        headers=owner,
        json={"driver": "kafka", "name": str(uuid4()), "endpoint": "broker:9092"},
    ).json()["id"]
    dest = client.post(C, headers=reader, json=_db_payload(name=str(uuid4()))).json()[
        "id"
    ]
    body = {
        "name": "Granted",
        "source_id": src,
        "destination_id": dest,
        "target": "events",
        "stream": {"topic": "orders", "partition": 0},
    }
    assert client.post(P, headers=reader, json=body).status_code == 403
    grants = C + src + "/grants"
    assert client.put(grants, headers=owner, json={"email": email}).is_success
    url = P + client.post(P, headers=reader, json=body).json()["id"]
    assert client.put(url + "/schedule?enabled=true", headers=reader).is_success
    assert client.delete(grants + "/" + uid, headers=owner).is_success
    with patch.object(KafkaAdapter, "read_batch") as read:
        failed = client.post(url + "/run", headers=reader).json()
        assert failed["status"] == "failed" and failed["next_run"] is None
        read.assert_not_called()
