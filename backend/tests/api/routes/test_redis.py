import os
from unittest.mock import patch
from uuid import uuid4

import pytest
from redis import Redis

from app.core.config import settings
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email

ROOT = settings.API_V1_STR + "/connectors/"


def test_redis_permissions(client, db, normal_user_token_headers):
    h = normal_user_token_headers
    payload = {
        "name": str(uuid4()),
        "driver": "redis",
        "host": "localhost",
        "password": "secret",
    }
    for invalid in ["-1", "1.5", "x", "2147483648"]:
        assert (
            client.post(
                ROOT, headers=h, json={**payload, "database": invalid}
            ).status_code
            == 422
        )
    saved = client.post(ROOT, headers=h, json=payload).json()
    assert (
        saved["database"] == "0" and saved["port"] == 6379 and saved["username"] is None
    )
    assert not saved["assistant_enabled"] and "password" not in saved
    base = ROOT + saved["id"]
    assert (
        client.post(base + "/query", headers=h, json={"sql": "SELECT 1"}).status_code
        == 422
    )
    email = random_email()
    reader = authentication_token_from_email(client=client, db=db, email=email)
    route = base + "/redis"
    assert client.get(route + "/keys", headers=reader).status_code == 403
    assert client.put(base + "/grants", headers=h, json={"email": email}).is_success
    token = client.post(base + "/keys", headers=h, json={"name": "read"}).json()[
        "token"
    ]
    key = {"Authorization": "Bearer " + token}
    with patch("app.modules.connectors.adapters.redis.Redis") as factory:
        conn = factory.return_value.__enter__.return_value
        conn.scan.return_value = (2**63, [b"a", b"gone"])
        conn.pipeline.return_value.__enter__.return_value.execute.return_value = [
            b"string",
            -1,
            b"none",
            -2,
        ]
        conn.pttl.return_value = -1
        conn.type.return_value = b"string"
        conn.getrange.return_value = b"hello"
        for actor in (reader, key):
            page = client.get(route + "/keys", headers=actor)
            assert page.headers["cache-control"] == "no-store"
            assert page.json()["cursor"] == str(2**63)
            assert [k["name"] for k in page.json()["keys"]] == ["a"]
            assert client.post(
                route + "/preview", headers=actor, json={"key": "YQ=="}
            ).json()["rows"] == [["hello"]]
            assert (
                client.put(
                    route + "/expiry",
                    headers=actor,
                    json={"key": "YQ==", "seconds": 20},
                ).status_code
                == 403
            )
        conn.expire.assert_not_called()
        for bad in [0, -1, False, "5", 1.5]:
            assert (
                client.put(
                    route + "/expiry", headers=h, json={"key": "YQ==", "seconds": bad}
                ).status_code
                == 422
            )
        assert (
            client.put(route + "/expiry", headers=h, json={"key": "YQ=="}).status_code
            == 422
        )
        assert (
            client.post(route + "/preview", headers=h, json={"key": "YQ"}).status_code
            == 422
        )
        assert client.put(
            route + "/expiry", headers=h, json={"key": "YQ==", "seconds": 30}
        ).is_success
        conn.expire.assert_called_once_with(b"a", 30)
        assert client.put(
            route + "/expiry", headers=h, json={"key": "YQ==", "seconds": None}
        ).is_success
        conn.persist.assert_called_once_with(b"a")


def test_redis_live(client, normal_user_token_headers):
    port = os.getenv("EC_TEST_REDIS_PORT")
    if not port:
        pytest.skip("Requires disposable Redis")
    h = normal_user_token_headers
    prefix = str(uuid4()) + ":"
    payload = {
        "host": "127.0.0.1",
        "port": int(port),
        "database": "3",
        "driver": "redis",
        "name": prefix,
    }
    saved = client.post(ROOT, headers=h, json=payload).json()
    base = ROOT + saved["id"]
    with Redis(host="127.0.0.1", port=int(port), db=3) as store:
        store.set(prefix + "s", b"x" * 2048)
        store.set(prefix.encode() + b"\xff", b"\x00\xff")
        store.hset(prefix + "h", "k", "v")
        store.sadd(prefix + "set", "item")
        store.rpush(prefix + "l", *range(40))
        store.zadd(prefix + "z", {"one": 1})
        store.xadd(prefix + "stream", {"x": "ok"})
        try:
            page = client.get(
                base + "/redis/keys", headers=h, params={"pattern": prefix + "*"}
            ).json()
            assert len(page["keys"]) == 7
            for key in page["keys"]:
                body = {"key": key["key"]}
                result = client.post(
                    base + "/redis/preview", headers=h, json=body
                ).json()
                assert result["rows"] and len(result["rows"]) <= 32
                if key["binary"]:
                    assert result["rows"][0][0].startswith("base64:")
                elif key["kind"] in ("list", "string"):
                    assert result["truncated"]
                route = base + "/redis/expiry"
                assert (
                    client.put(route, headers=h, json={**body, "seconds": 60}).json()[
                        "ttl_ms"
                    ]
                    > 0
                )
                assert (
                    client.put(route, headers=h, json={**body, "seconds": None}).json()[
                        "ttl_ms"
                    ]
                    is None
                )
        finally:
            for k in store.scan_iter(match=prefix + "*"):
                store.delete(k)
        assert (
            client.post(base + "/redis/preview", headers=h, json=body).status_code
            == 404
        )
