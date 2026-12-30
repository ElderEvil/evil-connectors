from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

from app.modules.connectors.adapters.kafka import KafkaAdapter
from app.modules.pipelines.models import Pipeline, PipelineRun
from tests.api.routes.test_connectors import _db_payload
from tests.api.routes.test_pipelines import C, P
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email


def test_metrics(client, db, normal_user_token_headers):
    h = normal_user_token_headers
    other = authentication_token_from_email(client=client, db=db, email=random_email())
    src = client.post(C, headers=h, json=_db_payload(name=str(uuid4()))).json()["id"]
    body = {
        "name": "Report",
        "source_id": src,
        "destination_id": src,
        "target": "archive",
        "sql": "SELECT 1",
    }
    pid = client.post(P, headers=h, json=body).json()["id"]
    now = datetime.now(UTC)

    def run(minutes, status="succeeded", duration=15):
        return PipelineRun(
            pipeline_id=UUID(pid),
            started_at=now - timedelta(minutes=minutes),
            trigger="manual",
            status=status,
            rows=2,
            duration_ms=duration,
        )

    db.add_all(
        [run(60), run(61), run(0), run(1, "running"), run(1, "failed", None)]
        + [run(1) for _ in range(101)]
    )
    db.commit()
    url = P + "metrics"
    with patch("app.modules.pipelines.service.utcnow", return_value=now):
        response = client.get(url, params={"pid": pid, "window": "1h"}, headers=h)
        assert response.headers["Cache-Control"] == "no-store"
        result = response.json()
        assert result["interval_minutes"] == 1
        buckets = result["buckets"]
        assert len(buckets) == 60 and buckets[0]["succeeded"] == 1
        assert buckets[1]["rows"] == 0
        assert buckets[-1] == {
            "started_at": buckets[-1]["started_at"],
            "succeeded": 101,
            "failed": 1,
            "rows": 202,
            "duration_ms": 1515,
            "timed_runs": 101,
        }
        assert (
            sum(b["rows"] for b in client.get(url, headers=h).json()["buckets"]) == 206
        )
        assert len(client.get(url + "?window=7d", headers=h).json()["buckets"]) == 28
        assert client.get(url + "?window=2d", headers=h).status_code == 422
        assert client.get(url + "?pid=" + pid, headers=other).status_code == 404
        assert not any(
            b["rows"] for b in client.get(url, headers=other).json()["buckets"]
        )
        key = client.post(C + src + "/keys", headers=h, json={"name": "key"}).json()[
            "token"
        ]
        assert (
            client.get(url, headers={"Authorization": "Bearer " + key}).status_code
            == 403
        )
        assert client.get(P + pid + "/lag", headers=h).status_code == 422
    client.delete(P + pid, headers=h)


def test_partition_lag(client, db, normal_user_token_headers):
    h = normal_user_token_headers
    other = authentication_token_from_email(client=client, db=db, email=random_email())
    dest = client.post(C, headers=h, json=_db_payload(name=str(uuid4()))).json()["id"]
    src = client.post(
        C,
        headers=h,
        json={"name": str(uuid4()), "driver": "kafka", "endpoint": "broker:9092"},
    ).json()["id"]
    body = {
        "name": "Orders",
        "source_id": src,
        "destination_id": dest,
        "target": "archive",
        "stream": {"topic": "orders", "partition": 0},
    }
    pid = client.post(P, headers=h, json=body).json()["id"]
    url = P + pid + "/lag"
    high = 2**54 + 3
    with patch.object(KafkaAdapter, "bounds", return_value=(5, high)) as bounds:
        assert client.get(url, headers=other).status_code == 404
        assert client.get(P + "metrics", headers=h).status_code == 200
        bounds.assert_not_called()
        job = db.get(Pipeline, UUID(pid))
        for cursor, state, lag in [
            (None, "uninitialized", None),
            ("4", "expired", None),
            (str(high + 1), "expired", None),
            (str(high - 1), "ready", "1"),
            (str(high), "ready", "0"),
        ]:
            job.next_offset = cursor
            db.commit()
            data = client.get(url, headers=h).json()
            assert (data["state"], data["lag"], data["next_offset"], data["end"]) == (
                state,
                lag,
                cursor,
                str(high),
            )
        bounds.reset_mock()
        client.delete(C + src, headers=h)
        assert client.get(url, headers=h).status_code == 404
        bounds.assert_not_called()
    client.delete(P + pid, headers=h)
