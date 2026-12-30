from datetime import UTC, datetime
from io import BytesIO
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from botocore.response import StreamingBody
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.config import settings
from app.core.crypto import decrypt_secret
from app.modules.connectors.models import Connector
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email

ROOT = f"{settings.API_V1_STR}/connectors"
CONFIG = {
    "driver": "s3",
    "endpoint": "https://storage.example.org",
    "access_key_id": "sample-id",
    "password": "unit-test-secret",
}
OBJ = {"Bucket": "reports", "Key": "2026/data #1.csv"}
QUERY = {"bucket": OBJ["Bucket"], "key": OBJ["Key"]}
ETAG = '"initial"'
NOW = datetime.now(UTC)
DATA = b"id,title\n1,hello\n"


@pytest.fixture
def s3():
    with patch("app.modules.connectors.adapters.s3.boto3.session.Session") as session:
        fake = session.return_value.client.return_value
        fake.get_paginator.return_value.paginate.return_value = [
            {"Buckets": [{"Name": "reports"}]}
        ]
        fake.head_object.return_value = {
            "ContentLength": len(DATA),
            "ETag": ETAG,
            "LastModified": NOW,
            "Metadata": {"owner": "test"},
        }
        fake.get_object.side_effect = lambda **_: {
            "Body": StreamingBody(BytesIO(DATA), len(DATA))
        }
        yield fake


def create(client, headers):
    resp = client.post(
        ROOT + "/", headers=headers, json={**CONFIG, "name": str(uuid4())}
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["region"] == "us-east-1" and data["has_password"]
    assert "unit-test-secret" not in resp.text
    assert not data["assistant_enabled"] and data["path"] is None
    return f"{ROOT}/{data['id']}"


def test_storage_config(client: TestClient, normal_user_token_headers, db: Session, s3):
    owner = normal_user_token_headers
    for invalid in [
        {"endpoint": "ftp://storage.org"},
        {"endpoint": "https://a:b@storage.org"},
        {"endpoint": "http://example.org/path"},
        {"endpoint": "http://example.org:70000"},
        {"access_key_id": ""},
        {"region": "bad/region"},
        {"password": None},
    ]:
        r = client.post(
            ROOT + "/", headers=owner, json={**CONFIG, "name": str(uuid4()), **invalid}
        )
        assert r.status_code == 422
    base = create(client, owner)
    cid = base.split("/")[-1]
    model = db.get(Connector, UUID(cid))
    assert (
        model
        and model.password_encrypted
        and decrypt_secret(model.password_encrypted) == CONFIG["password"]
    )
    assert client.post(ROOT + "/test", headers=owner, json=CONFIG).json()["ok"]
    assert client.post(base + "/test", headers=owner).json()["ok"]
    assert client.put(base, headers=owner, json={"region": "eu-west-1"}).json()[
        "has_password"
    ]
    assert (
        client.put(
            base, headers=owner, json={"endpoint": "https://other.org"}
        ).status_code
        == 422
    )
    assert (
        client.put(
            base, headers=owner, json={"driver": "sqlite", "path": "notes.sqlite"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            ROOT + "/test",
            headers=owner,
            json={
                **CONFIG,
                "connector_id": cid,
                "password": None,
                "endpoint": "https://other.org",
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            base + "/query", headers=owner, json={"sql": "SELECT 1"}
        ).status_code
        == 422
    )
    assert client.get(base + "/catalog/schemas", headers=owner).status_code == 422
    pg = client.post(
        ROOT + "/",
        headers=owner,
        json={
            "driver": "postgres",
            "name": str(uuid4()),
            "database": "db",
            "username": "u",
            "host": "example.org",
        },
    ).json()
    assert (
        client.get(f"{ROOT}/{pg['id']}/storage/buckets", headers=owner).status_code
        == 422
    )
    s3.get_paginator.side_effect = EndpointConnectionError(endpoint_url="private")
    failure = client.post(base + "/test", headers=owner).json()
    assert not failure["ok"] and "private" not in failure["message"]


def test_storage_permissions_and_objects(
    client: TestClient, normal_user_token_headers, db: Session, s3
):
    owner = normal_user_token_headers
    base = create(client, owner)
    url = base + "/storage"
    email = random_email()
    other = authentication_token_from_email(client=client, db=db, email=email)
    assert client.get(url + "/buckets", headers=other).status_code == 403
    s3.get_paginator.assert_not_called()
    assert client.put(base + "/grants", headers=owner, json={"email": email}).is_success
    assert client.get(base, headers=other).json()["access_key_id"] is None
    assert client.get(url + "/buckets", headers=other).json() == ["reports"]

    def key(write):
        token = client.post(
            base + "/keys",
            headers=owner,
            json={"name": str(uuid4()), "can_write": write},
        ).json()["token"]
        return {"Authorization": "Bearer " + token}

    read = key(False)
    writer = key(True)
    second = create(client, owner)
    assert client.get(second + "/storage/buckets", headers=writer).status_code == 403
    query = {"sql": "SELECT * FROM read_csv('s3://reports/2026/data #1.csv')"}
    assert client.post(second + "/query", headers=read, json=query).status_code == 403
    s3.get_object.assert_not_called()
    assert client.post(base + "/execute", headers=writer, json=query).status_code == 422
    for actor in [read, other]:
        result = client.post(base + "/query", headers=actor, json=query)
        assert result.status_code == 200, result.text
        assert result.json()["rows"] == [[1, "hello"]]

        assert (
            client.post(
                url + "/upload", headers=actor, params=QUERY, files={"file": DATA}
            ).status_code
            == 403
        )
        assert (
            client.delete(
                url + "/objects", headers=actor, params={**QUERY, "etag": ETAG}
            ).status_code
            == 403
        )
        assert (
            client.post(
                url + "/rename",
                headers=actor,
                params={"bucket": "reports"},
                json={"key": "key", "destination": "new", "etag": ETAG},
            ).status_code
            == 403
        )
    s3.put_object.assert_not_called()
    assert (
        client.post(
            url + "/upload", headers=writer, params=QUERY, files={"file": DATA}
        ).status_code
        == 201
    )
    s3.put_object.assert_called_once_with(**OBJ, Body=DATA, IfNoneMatch="*")
    s3.list_objects_v2.return_value = {
        "Contents": [
            {"Key": OBJ["Key"], "Size": len(DATA), "LastModified": NOW, "ETag": ETAG}
        ],
        "CommonPrefixes": [{"Prefix": "2026/Q1/"}],
        "NextContinuationToken": "next",
    }
    listing = client.get(
        url + "/objects",
        headers=read,
        params={"bucket": "reports", "prefix": "2026/", "limit": 2, "token": "abc"},
    ).json()
    assert listing["folders"] == ["2026/Q1/"] and listing["next_token"] == "next"
    assert listing["objects"][0]["key"] == OBJ["Key"]
    s3.list_objects_v2.assert_called_once_with(
        Bucket="reports",
        Prefix="2026/",
        MaxKeys=2,
        Delimiter="/",
        ContinuationToken="abc",
    )
    assert client.get(url + "/metadata", headers=read, params=QUERY).json()[
        "metadata"
    ] == {"owner": "test"}
    assert client.get(url + "/preview", headers=read, params=QUERY).json()["rows"] == [
        ["1", "hello"]
    ]
    download = client.get(url + "/download", headers=read, params=QUERY)
    assert (
        download.content == DATA
        and "data%20%231.csv" in download.headers["content-disposition"]
    )
    assert (
        client.delete(
            url + "/objects", headers=writer, params={**QUERY, "etag": "*"}
        ).status_code
        == 422
    )
    rename = {"key": OBJ["Key"], "destination": "renamed.csv", "etag": ETAG}
    assert (
        client.post(
            url + "/rename", headers=writer, params={"bucket": "reports"}, json=rename
        ).status_code
        == 204
    )
    s3.copy_object.assert_called_once_with(
        Bucket="reports",
        Key="renamed.csv",
        CopySource=OBJ,
        CopySourceIfMatch=ETAG,
        IfNoneMatch="*",
    )
    s3.delete_object.assert_called_once_with(**OBJ, IfMatch=ETAG)
    assert (
        client.delete(
            url + "/objects", headers=writer, params={**QUERY, "etag": ETAG}
        ).status_code
        == 204
    )
    for code, status in [(404, 404), (412, 409), (403, 400)]:
        s3.delete_object.side_effect = ClientError(
            {
                "ResponseMetadata": {"HTTPStatusCode": code},
                "Error": {"Message": "private details"},
            },
            "DeleteObject",
        )
        error = client.delete(
            url + "/objects", headers=writer, params={**QUERY, "etag": ETAG}
        )
        assert error.status_code == status and "private details" not in error.text
    result = client.post(
        url + "/rename", headers=writer, params={"bucket": "reports"}, json=rename
    )
    assert result.status_code == 409 and "Copy succeeded" in result.text
