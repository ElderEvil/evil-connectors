from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.config import settings
from app.modules.permissions.models import ConnectorKey
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email

ROOT = f"{settings.API_V1_STR}/connectors"


@pytest.fixture(autouse=True)
def file_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "CONNECTOR_FILE_ROOT", tmp_path)


def create(client: TestClient, headers: dict[str, str], driver: str = "sqlite") -> str:
    response = client.post(
        f"{ROOT}/",
        headers=headers,
        json={"name": str(uuid4()), "driver": driver, "path": f"demo.{driver}"},
    )
    assert response.status_code == 200, response.text
    base = f"{ROOT}/{response.json()['id']}"
    assert client.post(f"{base}/test", headers=headers).json()["ok"]
    return base


def test_sharing(
    client: TestClient, db: Session, normal_user_token_headers: dict[str, str]
) -> None:
    owner = normal_user_token_headers
    email = random_email()
    other = authentication_token_from_email(client=client, email=email, db=db)
    base = create(client, owner)
    assert client.get(base, headers=other).status_code == 403
    grant = client.put(base + "/grants", headers=owner, json={"email": email})
    assert grant.status_code == 200, grant.text
    assert client.get(base + "/access", headers=owner).json()["grants"] == [
        grant.json()
    ]
    shared = client.get(ROOT + "/", headers=other).json()["data"]
    assert (
        len(shared) == 1 and not shared[0]["can_manage"] and not shared[0]["can_write"]
    )
    assert (
        client.post(
            base + "/query", headers=other, json={"sql": "SELECT 1"}
        ).status_code
        == 200
    )
    write = {"sql": "CREATE TABLE notes (id int)"}
    assert client.post(base + "/execute", headers=other, json=write).status_code == 403
    assert (
        client.put(
            base + "/grants", headers=owner, json={"email": email, "can_write": True}
        ).status_code
        == 200
    )
    assert client.post(base + "/execute", headers=other, json=write).status_code == 200
    assert (
        client.post(base + "/keys", headers=other, json={"name": "other"}).status_code
        == 403
    )
    assert (
        client.post(
            ROOT + "/test",
            headers=other,
            json={
                "connector_id": shared[0]["id"],
                "driver": "sqlite",
                "path": "other.db",
            },
        ).status_code
        == 403
    )
    assert client.delete(base, headers=other).status_code == 403
    assert (
        client.delete(
            base + "/grants/" + grant.json()["user_id"], headers=owner
        ).status_code
        == 204
    )
    assert client.get(base, headers=other).status_code == 403


def test_scoped_keys(
    client: TestClient, db: Session, superuser_token_headers: dict[str, str]
) -> None:
    owner = superuser_token_headers
    base = create(client, owner)
    second = create(client, owner)
    response = client.post(base + "/keys", headers=owner, json={"name": "editor"})
    assert response.status_code == 201, response.text
    assert response.headers["cache-control"] == "no-store"
    key = response.json()
    token = key["token"]
    headers = {"Authorization": "Bearer " + token}
    stored = db.get(ConnectorKey, UUID(key["id"]))
    assert stored and token not in stored.digest
    listing = client.get(base + "/access", headers=owner)
    assert token not in listing.text and stored.digest not in listing.text
    assert client.get(ROOT + "/", headers=headers).json()["count"] == 1
    assert client.get(base + "/catalog/schemas", headers=headers).status_code == 200
    assert (
        client.post(
            base + "/query", headers=headers, json={"sql": "SELECT 1"}
        ).status_code
        == 200
    )
    write = {"sql": "CREATE TABLE notes (id int)"}
    assert (
        client.post(base + "/execute", headers=headers, json=write).status_code == 403
    )
    assert client.get(second, headers=headers).status_code == 403
    assert client.get(base + "/access", headers=headers).status_code == 403
    assert (
        client.get(settings.API_V1_STR + "/users/me", headers=headers).status_code
        == 403
    )
    assert (
        client.post(ROOT + "/", headers=headers, json={"name": "test"}).status_code
        == 403
    )
    assert (
        client.delete(second + "/keys/" + key["id"], headers=owner).status_code == 404
    )
    assert client.delete(base + "/keys/" + key["id"], headers=owner).status_code == 204
    assert client.get(base, headers=headers).status_code == 401
    key = client.post(
        base + "/keys", headers=owner, json={"name": "writer", "can_write": True}
    ).json()
    headers = {"Authorization": "Bearer " + key["token"]}
    assert (
        client.post(base + "/execute", headers=headers, json=write).status_code == 200
    )
    assert (
        client.put(base, headers=headers, json={"name": "changed"}).status_code == 403
    )
    stored = db.get(ConnectorKey, UUID(key["id"]))
    assert stored
    stored.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    assert client.get(base, headers=headers).status_code == 401


@pytest.mark.parametrize("driver", ["sqlite", "duckdb"])
def test_file_restrictions(
    client: TestClient,
    normal_user_token_headers: dict[str, str],
    tmp_path: Path,
    driver: str,
) -> None:
    headers = normal_user_token_headers
    base = create(client, headers, driver)
    owner_id = client.get(base, headers=headers).json()["owner_id"]
    target = tmp_path / "outside.db"
    for name in ["../outside.db", str(target), "nested/file.db"]:
        body = {"name": str(uuid4()), "driver": driver, "path": name}
        assert client.post(ROOT + "/", headers=headers, json=body).status_code == 422
        assert (
            client.post(ROOT + "/test", headers=headers, json=body).status_code == 422
        )
    sql = f"ATTACH '{target}' AS outside"
    assert (
        client.post(base + "/execute", headers=headers, json={"sql": sql}).status_code
        == 400
    )
    assert not target.exists()
    path = tmp_path / owner_id / f"demo.{driver}"
    path.rename(target)
    path.symlink_to(target)
    assert (
        client.post(
            base + "/query", headers=headers, json={"sql": "SELECT 1"}
        ).status_code
        == 422
    )
