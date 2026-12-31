"""A slow source must not hold a connection from the application's own pool."""

from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from sqlmodel import Session

from app.core.config import settings
from app.core.db import engine
from app.modules.connectors.adapters.kafka import KafkaAdapter
from app.modules.connectors.adapters.kubernetes import KubernetesAdapter
from app.modules.connectors.adapters.mongodb import MongoAdapter
from app.modules.connectors.adapters.postgres import PostgresAdapter
from app.modules.connectors.adapters.redis import RedisAdapter
from app.modules.connectors.adapters.s3 import S3Adapter
from app.modules.pipelines.models import Pipeline
from app.modules.pipelines.service import run_due
from tests.api.routes.test_connectors import _db_payload

C = settings.API_V1_STR + "/connectors/"
P = settings.API_V1_STR + "/pipelines/"
S3 = {
    "driver": "s3",
    "endpoint": "https://example.org",
    "access_key_id": "demo",
    "password": "sample",
}
KAFKA = {"driver": "kafka", "endpoint": "broker.example:9092", "sslmode": "disable"}
MONGO = {"driver": "mongodb", "endpoint": "mongodb://db.example:27017/app"}
REDIS = {"driver": "redis", "host": "cache.example", "sslmode": "disable"}


class Reached(Exception):
    """Stop at the source call. These tests never open a remote connection."""


@pytest.mark.parametrize(
    ("body", "adapter", "call", "method", "path", "payload"),
    [
        ({}, PostgresAdapter, "list_schemas", "GET", "/catalog/schemas", None),
        ({}, PostgresAdapter, "list_tables", "GET", "/catalog/tables", None),
        (
            {},
            PostgresAdapter,
            "list_columns",
            "GET",
            "/catalog/tables/public/user/columns",
            None,
        ),
        (
            {},
            PostgresAdapter,
            "fetch_rows",
            "GET",
            "/catalog/tables/public/user/rows",
            None,
        ),
        (
            {},
            PostgresAdapter,
            "foreign_keys",
            "GET",
            "/catalog/relationships?schema=public",
            None,
        ),
        ({}, PostgresAdapter, "test_connection", "POST", "/test", None),
        ({}, PostgresAdapter, "execute_query", "POST", "/query", {"sql": "SELECT 1"}),
        (
            {},
            PostgresAdapter,
            "execute_statement",
            "POST",
            "/execute",
            {"sql": "SELECT 1"},
        ),
        (S3, S3Adapter, "buckets", "GET", "/storage/buckets", None),
        (S3, S3Adapter, "objects", "GET", "/storage/objects?bucket=files", None),
        (KAFKA, KafkaAdapter, "topics", "GET", "/kafka/topics", None),
        (MONGO, MongoAdapter, "collections", "GET", "/mongodb/collections", None),
        (REDIS, RedisAdapter, "scan", "GET", "/redis/keys", None),
    ],
)
def test_source_calls_hold_no_application_connection(
    client, normal_user_token_headers, body, adapter, call, method, path, payload
):
    h = normal_user_token_headers
    created = client.post(
        C, headers=h, json={**(body or _db_payload()), "name": str(uuid4())}
    )
    assert created.is_success, created.text
    base = engine.pool.checkedout()
    held = []

    def source(*_args, **_kwargs):
        held.append(engine.pool.checkedout() - base)
        raise Reached

    with patch.object(adapter, call, source), pytest.raises(Reached):
        client.request(method, C + created.json()["id"] + path, headers=h, json=payload)
    assert held == [0]


def test_unsaved_connection_test_holds_no_connection(client, normal_user_token_headers):
    base = engine.pool.checkedout()
    held = []

    def source(_self):
        held.append(engine.pool.checkedout() - base)
        raise Reached

    with (
        patch.object(PostgresAdapter, "test_connection", source),
        pytest.raises(Reached),
    ):
        client.post(C + "test", headers=normal_user_token_headers, json=_db_payload())
    assert held == [0]


def test_report_with_api_key_holds_no_connection(client, normal_user_token_headers):
    h = normal_user_token_headers
    cid = client.post(
        C,
        headers=h,
        json={
            "driver": "kubernetes",
            "name": str(uuid4()),
            "endpoint": "https://cluster.example/api/v1/namespaces/a/configmaps/b",
            "password": "sample",
        },
    ).json()["id"]
    key = client.post(C + cid + "/keys", headers=h, json={"name": "reader"}).json()
    base = engine.pool.checkedout()
    held = []

    def source(_self):
        held.append(engine.pool.checkedout() - base)
        raise Reached

    with patch.object(KubernetesAdapter, "report", source), pytest.raises(Reached):
        client.get(
            C + cid + "/prowler", headers={"Authorization": "Bearer " + key["token"]}
        )
    assert held == [0]


def test_stream_batch_keeps_its_row_lock(client, normal_user_token_headers):
    """Releasing the lock mid-batch would let a second worker replay the offsets."""
    h = normal_user_token_headers

    def connect(body):
        return client.post(C, headers=h, json={**body, "name": str(uuid4())}).json()[
            "id"
        ]

    job = client.post(
        P,
        headers=h,
        json={
            "source_id": connect(KAFKA),
            "destination_id": connect(_db_payload()),
            "name": "Locked",
            "target": "events",
            "stream": {"topic": "events", "partition": 0, "start": "earliest"},
        },
    )
    assert job.status_code == 201, job.text
    pid = UUID(job.json()["id"])
    second_worker = []

    def source(*_args, **_kwargs):
        with Session(engine) as other:
            second_worker.append(run_due(other))
        raise RuntimeError

    with Session(engine) as session:
        item = session.get(Pipeline, pid)
        item.next_run = datetime.now(UTC) - timedelta(seconds=1)
        session.commit()
        with patch.object(KafkaAdapter, "read_batch", source):
            assert run_due(session)
    assert second_worker == [False]
    assert client.delete(P + str(pid), headers=h).status_code == 204
