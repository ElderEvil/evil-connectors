from datetime import timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx
import pytest
from evillab_kit import utcnow

from app.core.config import settings
from app.modules.pipelines.models import PipelineRun
from tests.api.routes.test_connectors import _db_payload
from tests.api.routes.test_pipelines import C, P
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email


@pytest.fixture
def scenario(client, db, normal_user_token_headers, monkeypatch):
    monkeypatch.setattr(settings, "JEV_ENABLED", True)
    monkeypatch.setattr(settings, "TYPESAFE_API_KEY_FILE", None)
    monkeypatch.setenv("TYPESAFE_API_KEY", "test-only-key")
    h = normal_user_token_headers
    src = client.post(C, headers=h, json=_db_payload(name=str(uuid4()))).json()["id"]
    body = {
        "name": "private-name",
        "source_id": src,
        "destination_id": src,
        "target": "private_target",
        "sql": "SELECT 'secret'",
    }
    pid = client.post(P, headers=h, json=body).json()["id"]
    now = utcnow()
    runs = [
        PipelineRun(
            pipeline_id=UUID(pid),
            trigger="scheduled",
            phase="writing destination",
            duration_ms=15999,
            status="failed",
            error="secret exception",
            output="secret object",
            started_at=now - timedelta(minutes=i),
        )
        for i in range(8)
    ]
    runs[2].phase = "checking access"
    runs[3].status = "succeeded"
    runs[7].status = "running"
    db.add_all(runs)
    db.commit()
    with patch("app.modules.pipelines.jev.httpx.post") as post:
        yield post, h, src, P + pid + "/history", runs
    client.delete(P + pid, headers=h)


def provider(choice="destination", confidence=0.89):
    return httpx.Response(
        200,
        request=httpx.Request("POST", "https://api.typesafe.ai/v1/systemone"),
        json={
            "answers": {
                "next_check": {
                    "type": "choice",
                    "choice": choice,
                    "confidence": confidence,
                    "extra": "untrusted prose",
                }
            }
        },
    )


def test_jev_uses_allowlist_and_reuses_decision(client, scenario):
    post, h, src, history, runs = scenario
    assert next(
        row
        for row in client.get(history, headers=h).json()
        if row["id"] == str(runs[0].id)
    )["jev_available"]
    post.assert_not_called()
    url = f"{history}/{runs[0].id}/triage"
    post.return_value = provider()
    response = client.post(url, headers=h)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    result = response.json()
    assert result["choice"] == "destination" and not result["review_required"]
    assert "untrusted" not in response.text
    assert client.post(url, headers=h).json() == result
    assert (
        next(
            row
            for row in client.get(history, headers=h).json()
            if row["id"] == str(runs[0].id)
        )["assessment"]
        == result
    )
    post.assert_called_once()
    call = post.call_args
    assert call.args == ("https://api.typesafe.ai/v1/systemone",)
    assert call.kwargs["follow_redirects"] is False
    assert call.kwargs["headers"] == {"Authorization": "Bearer test-only-key"}
    payload = call.kwargs["json"]
    assert (
        payload["state"]
        == result["evidence"]
        == {
            "phase": "destination",
            "trigger": "scheduled",
            "duration": "over_15s",
            "earlier_attempts": 5,
            "earlier_failures": 4,
            "same_phase_failures": 3,
        }
    )
    assert all(
        val not in str(payload)
        for val in ["secret", "private", src, str(runs[0].id), "test-only-key"]
    )


def test_jev_restricted(client, db, scenario, monkeypatch):
    post, h, src, history, runs = scenario
    url = f"{history}/{runs[0].id}/triage"
    other = authentication_token_from_email(client=client, db=db, email=random_email())
    assert client.post(url, headers=other).status_code == 404
    key = client.post(
        C + src + "/keys", headers=h, json={"name": "key", "can_write": True}
    ).json()["token"]
    assert (
        client.post(url, headers={"Authorization": "Bearer " + key}).status_code == 403
    )
    assert client.post(f"{history}/{uuid4()}/triage", headers=h).status_code == 404
    for i in (3, 7):
        assert (
            client.post(f"{history}/{runs[i].id}/triage", headers=h).status_code == 422
        )
    monkeypatch.setattr(settings, "JEV_ENABLED", False)
    assert not next(
        row
        for row in client.get(history, headers=h).json()
        if row["id"] == str(runs[0].id)
    )["jev_available"]
    assert client.post(url, headers=h).status_code == 503
    monkeypatch.setattr(settings, "JEV_ENABLED", True)
    monkeypatch.delenv("TYPESAFE_API_KEY")
    assert client.post(url, headers=h).status_code == 503
    monkeypatch.setenv("TYPESAFE_API_KEY", "test-only-key")
    client.delete(C + src, headers=h)
    assert client.post(url, headers=h).status_code == 404
    post.assert_not_called()


def test_jev_human_review(client, db, scenario):
    post, h, _, history, runs = scenario
    run = runs[0]
    run.phase = run.trigger = "unknown private text"
    run.duration_ms = None
    db.commit()
    post.return_value = provider("source", 0.21)
    result = client.post(f"{history}/{run.id}/triage", headers=h).json()
    assert result["review_required"]
    for field in ("phase", "trigger", "duration"):
        assert result["evidence"][field] == "unknown"


def test_jev_provider_failure_is_safe(client, scenario):
    post, h, _, history, runs = scenario
    post.side_effect = [
        httpx.TimeoutException("private"),
        provider("bad choice"),
        provider(confidence=1.1),
        httpx.Response(
            307, request=httpx.Request("POST", "https://example.org"), text="private"
        ),
    ]
    for run in (runs[0], runs[1], runs[2], runs[4]):
        url = f"{history}/{run.id}/triage"
        response = client.post(url, headers=h)
        assert response.status_code == 503 and response.json() == {
            "detail": "Jev triage is unavailable"
        }
        assert client.post(url, headers=h).status_code == 409
    assert post.call_count == 4


@pytest.mark.parametrize(
    ("choice", "confidence", "review"),
    [
        ("destination", 0.749, True),
        ("destination", 0.75, False),
        ("review", 0.99, True),
        ("source", 0.99, True),
        ("recurring", 0.90, False),
    ],
)
def test_jev_checks_decision_against_evidence(
    client, scenario, choice, confidence, review
):
    post, h, _, history, runs = scenario
    post.return_value = provider(choice, confidence)
    result = client.post(f"{history}/{runs[0].id}/triage", headers=h).json()
    assert result["review_required"] is review


def test_jev_reserves_before_provider_call(client, scenario):
    post, h, _, history, runs = scenario
    url = f"{history}/{runs[0].id}/triage"

    def while_pending(*_args, **_kwargs):
        assert client.post(url, headers=h).status_code == 409
        return provider()

    post.side_effect = while_pending
    assert client.post(url, headers=h).status_code == 200
    post.assert_called_once()


def test_key_file_is_optional_and_reloaded(client, scenario, tmp_path, monkeypatch):
    post, h, _, history, runs = scenario
    path = tmp_path / "key"
    monkeypatch.setattr(settings, "TYPESAFE_API_KEY_FILE", path)
    monkeypatch.delenv("TYPESAFE_API_KEY")
    url = f"{history}/{runs[0].id}/triage"
    for invalid in (None, "", "first\nsecond"):
        if invalid is not None:
            path.write_text(invalid)
        assert client.post(url, headers=h).status_code == 503
    post.assert_not_called()
    post.return_value = provider()
    for index, key in enumerate(("one", "two", "environment")):
        if index == 2:
            monkeypatch.setenv("TYPESAFE_API_KEY", key)
        else:
            path.write_text(key + "\n")
        response = client.post(f"{history}/{runs[index].id}/triage", headers=h)
        assert response.status_code == 200
        assert post.call_args.kwargs["headers"] == {"Authorization": "Bearer " + key}
    monkeypatch.setattr(settings, "JEV_ENABLED", False)
    assert not any(r["jev_available"] for r in client.get(history, headers=h).json())
