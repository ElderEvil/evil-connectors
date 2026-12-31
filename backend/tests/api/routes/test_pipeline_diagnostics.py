from unittest.mock import patch
from uuid import uuid4

import pytest

from app.core.config import settings
from app.modules.connectors.adapters.base import AdapterError
from app.modules.pipelines.diagnostics import projection
from tests.api.routes.test_access import create
from tests.api.routes.test_connectors import _db_payload
from tests.api.routes.test_pipeline_triage import provider
from tests.api.routes.test_pipelines import ROOT, C, P
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email


@pytest.mark.parametrize("driver", ["sqlite", "duckdb"])
def test_destination_checks(
    client, db, normal_user_token_headers, tmp_path, monkeypatch, driver
):
    monkeypatch.setattr(settings, "CONNECTOR_FILE_ROOT", tmp_path)
    monkeypatch.setattr(settings, "JEV_ENABLED", True)
    monkeypatch.setenv("TYPESAFE_API_KEY", "test-only-key")
    h = normal_user_token_headers
    base = create(client, h, driver)
    dest = base.split("/")[-1]
    body = {
        "name": "Draft",
        "source_id": dest,
        "destination_id": dest,
        "target": "orders_archive",
        "sql": "SELECT 101 AS order_id, 'private' AS label",
    }
    job = P + client.post(P, headers=h, json=body).json()["id"]
    assert client.post(job + "/run", headers=h).json()["status"] == "failed"
    history = job + "/history"
    run = client.get(history, headers=h).json()[0]
    url = history + "/" + run["id"]
    check = url + "/diagnostics"
    other = authentication_token_from_email(client=client, db=db, email=random_email())
    assert client.post(check, headers=other).status_code == 404
    assert client.post(f"{history}/{uuid4()}/diagnostics", headers=h).status_code == 404
    with patch("app.modules.pipelines.jev.httpx.post", return_value=provider()) as post:
        response = client.post(check, headers=h)
        assert response.headers["cache-control"] == "no-store"
        assert (
            response.json()["draft"]
            == 'CREATE TABLE "orders_archive" (\n  "order_id" BIGINT,\n  "label" TEXT\n);'
        )
        assert client.post(check, headers=h).json()["status"] == "missing"
        assert client.post(url + "/triage", headers=h).status_code == 409
        post.assert_not_called()

        def execute(sql):
            assert client.post(
                base + "/execute", headers=h, json={"sql": sql}
            ).is_success

        execute("CREATE TABLE orders_archive (order_id BIGINT)")
        assert client.post(check, headers=h).json()["missing_columns"] == ["label"]
        execute("ALTER TABLE orders_archive ADD COLUMN label TEXT")
        assert client.post(check, headers=h).json()["status"] == "matched"
        with patch(
            f"app.modules.connectors.adapters.{driver}.{'SQLite' if driver == 'sqlite' else 'DuckDB'}Adapter.list_tables",
            side_effect=AdapterError("secret"),
        ):
            unavailable = client.post(check, headers=h)
            assert (
                unavailable.json()["status"] == "unavailable"
                and "secret" not in unavailable.text
            )
        assert client.post(url + "/triage", headers=h).is_success
        state = post.call_args.kwargs["json"]["state"]
        assert (
            state["destination_visible"] is True and state["column_names_match"] is True
        )
        assert all(
            secret not in str(state)
            for secret in ("private", "orders_archive", "label", "order_id")
        )
    assert client.put(job, headers=h, json=body).is_success
    assert client.post(check, headers=h).status_code == 409
    client.delete(job, headers=h)


def test_conservative_projection():
    assert projection("SELECT * FROM items", "sqlite") == {}
    assert projection("SELECT a AS id, b AS id FROM items", "sqlite") == {}
    assert projection('SELECT 1 AS "unsafe name"', "sqlite") == {}
    assert projection(
        'SELECT userId, count(*) AS "Total" FROM items GROUP BY userId', "postgres"
    ) == {"userid": None, "Total": None}


def test_postgres_catalog_and_revoked_write(client, db, normal_user_token_headers):

    h = normal_user_token_headers
    other = authentication_token_from_email(client=client, db=db, email=random_email())
    email = client.get(ROOT + "/users/me", headers=h).json()["email"]

    def connect(headers):
        return client.post(
            C, headers=headers, json=_db_payload(name=str(uuid4()))
        ).json()["id"]

    src = connect(h)
    dest = connect(other)
    base = C + dest

    def grant(write):
        assert client.put(
            base + "/grants", headers=other, json={"email": email, "can_write": write}
        ).is_success

    grant(True)
    target = "diag_" + uuid4().hex
    body = {
        "name": "Catalog",
        "source_id": src,
        "destination_id": dest,
        "target": target,
        "sql": "SELECT 1 AS order_id",
    }
    job = P + client.post(P, headers=h, json=body).json()["id"]
    try:
        assert client.post(job + "/run", headers=h).json()["status"] == "failed"
        run = client.get(job + "/history", headers=h).json()[0]
        check = job + "/history/" + run["id"] + "/diagnostics"
        token = client.post(C + src + "/keys", headers=h, json={"name": "key"}).json()[
            "token"
        ]
        assert (
            client.post(check, headers={"Authorization": "Bearer " + token}).status_code
            == 403
        )
        assert client.post(check, headers=h).json()["status"] == "not_visible"
        assert client.post(
            base + "/execute",
            headers=other,
            json={"sql": f"CREATE TABLE {target} (order_id int)"},
        ).is_success
        assert client.post(check, headers=h).json()["status"] == "matched"
        grant(False)
        assert client.post(check, headers=h).status_code == 403
    finally:
        client.post(
            base + "/execute",
            headers=other,
            json={"sql": f"DROP TABLE IF EXISTS {target}"},
        )
        client.delete(job, headers=h)
