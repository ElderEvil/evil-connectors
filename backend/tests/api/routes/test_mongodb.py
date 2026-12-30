import os
from unittest.mock import patch
from uuid import uuid4

import pytest
from bson import BSON, ObjectId
from bson.raw_bson import RawBSONDocument
from evillab_kit import InvalidInput

from app.core.config import settings
from app.modules.connectors.adapters.base import ConnectionConfig
from app.modules.connectors.adapters.mongodb import MongoAdapter, parse_filter, preview
from app.modules.documents.schemas import DocumentPage, FindDocuments
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email

ROOT = settings.API_V1_STR + "/connectors/"
URI = "mongodb://127.0.0.1:57017/shop"


def test_mongo_access(client, db, normal_user_token_headers):
    h = normal_user_token_headers
    data = {
        "driver": "mongodb",
        "name": str(uuid4()),
        "endpoint": URI,
        "username": "demo",
        "password": "private-token",
    }
    for endpoint in [
        "mongodb://localhost",
        "mongodb://user:pass@host/db",
        "mongodb://localhost/db?tlsInsecure=true",
        "mongodb+srv://db:333/shop",
        "mongodb://host/db?authSource=x&authSource=y",
        "https://host/db",
    ]:
        assert (
            client.post(
                ROOT, headers=h, json={**data, "endpoint": endpoint}
            ).status_code
            == 422
        )
    assert (
        client.post(ROOT, headers=h, json={**data, "password": None}).status_code == 422
    )
    created = client.post(ROOT, headers=h, json=data)
    assert created.is_success and "private-token" not in created.text
    saved = created.json()
    assert (
        saved["has_password"]
        and saved["database"] == "shop"
        and not saved["assistant_enabled"]
    )
    base = ROOT + saved["id"]
    path = base + "/mongodb"
    for change in [
        {"username": "other"},
        {"endpoint": "mongodb+srv://example.org/shop"},
        {"driver": "sqlite", "path": "demo.db"},
    ]:
        assert client.put(base, headers=h, json=change).status_code == 422
    assert (
        client.post(
            ROOT + "test",
            headers=h,
            json={
                "connector_id": saved["id"],
                "driver": "mongodb",
                "username": "demo",
                "endpoint": "mongodb://other/shop",
            },
        ).status_code
        == 422
    )
    assert (
        client.post(base + "/query", headers=h, json={"sql": "SELECT 1"}).status_code
        == 422
    )
    assert (
        client.post(base + "/execute", headers=h, json={"sql": "SELECT 1"}).status_code
        == 422
    )
    other = random_email()
    reader = authentication_token_from_email(client=client, db=db, email=other)
    assert client.get(path + "/collections", headers=reader).status_code == 403
    assert client.put(base + "/grants", headers=h, json={"email": other}).is_success
    token = client.post(base + "/keys", headers=h, json={"name": "read"}).json()[
        "token"
    ]
    key = {"Authorization": "Bearer " + token}
    with (
        patch.object(MongoAdapter, "collections", return_value=["orders"]),
        patch.object(
            MongoAdapter,
            "find_documents",
            return_value=DocumentPage(documents=[], has_more=False),
        ),
    ):
        assert client.get(path + "/collections", headers=reader).json() == ["orders"]
        result = client.post(path + "/find", headers=key, json={"collection": "orders"})
        assert (
            result.headers["cache-control"] == "no-store"
            and result.json()["documents"] == []
        )
        assert (
            client.post(
                path + "/find", headers=key, json={"collection": "orders", "limit": 51}
            ).status_code
            == 422
        )
        second = client.post(
            ROOT,
            headers=h,
            json={
                **data,
                "name": str(uuid4()),
                "endpoint": "mongodb+srv://cluster.example/shop?authSource=admin",
            },
        ).json()
        assert (
            client.get(
                ROOT + second["id"] + "/mongodb/collections", headers=key
            ).status_code
            == 403
        )


def test_filters_and_bounds():
    oid = ObjectId()
    assert parse_filter('{"_id":{"$oid":"' + str(oid) + '"}}') == {"_id": oid}
    raw = '{"customer.city":{"$in":["Kyiv","Lviv"]},"amount":{"$gt":5,"$lte":90.5},"shipped":{"$exists":true}}'
    assert parse_filter(raw)["customer.city"] == {"$in": ["Kyiv", "Lviv"]}
    for invalid in [
        "[1]",
        "{",
        '{"$where":"anything"}',
        '{"x":{"$regex":"a"}}',
        '{"x":{"$in":[{"$gt":0}]}}',
        '{"x":{"$oid":"bad"}}',
        '{"x":{"$exists":1}}',
        '{"x":NaN}',
        '{"x.y.$z":true}',
    ]:
        with pytest.raises(InvalidInput):
            parse_filter(invalid)
    adapter = MongoAdapter(ConnectionConfig(endpoint=URI))
    with pytest.raises(InvalidInput):
        adapter.find_documents(FindDocuments(collection="system.users"))
    assert preview(RawBSONDocument(BSON.encode({"x": "x" * 70000}))).truncated


def test_live_mongodb():
    password = os.getenv("EC_TEST_MONGO_PASSWORD")
    if not password:
        pytest.skip("Requires local MongoDB demo")
    adapter = MongoAdapter(
        ConnectionConfig(endpoint=URI, username="browser", password=password)
    )
    assert adapter.test_connection().ok
    assert "orders" in adapter.collections()
    first = adapter.find_documents(FindDocuments(collection="orders", limit=1))
    second = adapter.find_documents(
        FindDocuments(collection="orders", offset=1, limit=1)
    )
    assert first.has_more and first.documents != second.documents
    assert all(
        k in first.documents[0].content for k in ["$oid", "$date", "$numberDecimal"]
    )
    found = adapter.find_documents(
        FindDocuments(collection="orders", filter_json='{"order_id":10001}')
    )
    assert found.documents == first.documents
