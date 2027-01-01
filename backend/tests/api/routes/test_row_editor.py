from uuid import uuid4

import psycopg
import pytest
from sqlalchemy import text

from app.core.db import engine
from tests.api.routes.test_connectors import _create_connector
from tests.api.test_mcp import bearer
from tests.api.test_tokens import T, issue
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email


@pytest.fixture
def editor(client, normal_user_token_headers):
    owner = normal_user_token_headers
    base = "/api/v1/connectors/" + _create_connector(client, owner)["id"]
    schema = "edit_" + uuid4().hex
    with engine.begin() as db:
        db.exec_driver_sql(f"CREATE SCHEMA {schema}")
        db.exec_driver_sql(f"SET LOCAL search_path TO {schema}")
        db.exec_driver_sql("""CREATE TABLE parent(id integer primary key)""")
        db.exec_driver_sql("""CREATE TABLE "Order items" (
          tenant integer default 1, "line id" bigint generated always as identity,
          "user""name" text DEFAULT 'guest', note text, price numeric, posted timestamptz,
          payload json, raw bytea, tags bigint[], ratio float8,
          label text generated always as (upper(note)) stored,
          ref integer references parent(id), primary key (tenant,"line id"))""")
        db.exec_driver_sql("""INSERT INTO "Order items"(note,price,posted,payload,raw,tags,ratio)
          VALUES ('before',12345678901234567890.000010,'2026-01-01 10:20:30.123456+00',
            '{ "a": 1, "a": 2 }',decode('00ff','hex'),ARRAY[9007199254740993],1.0000000000000002)""")
        db.exec_driver_sql(
            """ALTER TABLE "Order items" ALTER COLUMN "line id" RESTART WITH 9007199254740993"""
        )
        db.exec_driver_sql("""INSERT INTO "Order items" DEFAULT VALUES""")
        db.exec_driver_sql("CREATE TABLE plain (val text)")
        db.exec_driver_sql("CREATE VIEW sample AS SELECT * FROM plain")
    try:
        yield owner, base, {"schema": schema, "table": "Order items"}
    finally:
        with engine.begin() as db:
            db.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        client.delete(base, headers=owner)


def change(original=None, **values):
    return {
        "kind": "insert" if original is None else "update" if values else "delete",
        "original": original,
        "values": values,
    }


def test_exact_rows(client, editor):
    owner, base, params = editor

    def page():
        result = client.get(base + "/edit-rows", params=params, headers=owner)
        assert result.is_success, result.text
        return result.json()

    first = page()

    def save(*changes):
        return client.post(
            base + "/edit-rows",
            params=params,
            headers=owner,
            json={"revision": first["revision"], "changes": changes},
        )

    a, b = first["rows"]
    assert [c["name"] for c in first["columns"] if c["primary"]] == [
        "tenant",
        "line id",
    ]
    assert a["cells"][4:10] == [
        "12345678901234567890.000010",
        "2026-01-01 10:20:30.123456+00",
        '{ "a": 1, "a": 2 }',
        "\\x00ff",
        "{9007199254740993}",
        "1.0000000000000002",
    ]
    assert b["cells"][1] == "9007199254740993"
    for field in ("label", "line id", "no such column"):
        assert not save(change(a, **{field: "bad"})).is_success
    # Even a correct physical version cannot bypass full original matching.
    forged = {**a, "cells": [*a["cells"][:6], "{}", *a["cells"][7:]]}
    assert save(change(forged)).status_code == 409
    result = save(
        change(a, note="", **{'user"name': None}),
        change(b),
        change(note="private-literal"),
    )
    assert result.status_code == 200, result.text
    assert result.json()["affected_rows"] == 3
    updated, inserted = sorted(page()["rows"], key=lambda r: int(r["cells"][1]))
    assert updated["cells"][2:4] == [None, ""]
    assert updated["cells"][4:10] == a["cells"][4:10]
    assert inserted["cells"][2:4] == ["guest", "private-literal"]
    history = client.get("/api/v1/dashboard/", headers=owner).json()["runs"][0]
    assert history["snippet"] == "Edit rows: insert 1, update 1, delete 1"
    assert history["rows"] == 3

    values = {
        "price": "98765432109876543210.000003",
        "posted": "2026-02-01 10:20:30.000009+00",
        "payload": '{ "x": 1, "x": 2 }',
        "raw": "\\x00acff",
        "tags": "{-9007199254740993,20}",
        "ratio": "1.0000000000000004",
    }
    assert save(change(updated, **values)).is_success
    again = next(r for r in page()["rows"] if r["cells"][:2] == a["cells"][:2])
    assert again["cells"][4:10] == list(values.values())


def test_atomic_conflicts(client, editor):
    owner, base, params = editor
    url = base + "/edit-rows"

    def page():
        return client.get(url, params=params, headers=owner).json()

    start = page()
    a, b = start["rows"]

    def fail(last):
        response = client.post(
            url,
            params=params,
            headers=owner,
            json={
                "revision": start["revision"],
                "changes": [change(a, note="not committed"), last],
            },
        )
        assert not response.is_success and "Change 2" in response.text, response.text
        assert (
            "private-value" not in response.text
            and "postgres" not in response.text.lower()
        )
        assert a in page()["rows"]
        return response

    assert "ref" in fail(change(b, ref="3000")).text
    assert "price" in fail(change(b, price="private-value")).text
    with engine.begin() as db:
        db.execute(
            text(
                f"""UPDATE {params["schema"]}."Order items" SET price=7 WHERE "line id"=9007199254740993"""
            )
        )
    assert fail(change(b, note="other")).status_code == 409
    assert fail(change(b)).status_code == 409


def test_row_permissions(client, editor, db, superuser_token_headers):
    owner, base, params = editor
    url = base + "/edit-rows"
    email = random_email()
    other = authentication_token_from_email(client=client, db=db, email=email)
    page = client.get(url, params=params, headers=owner).json()

    def attempt(headers, status):
        assert client.get(url, params=params, headers=headers).status_code == status
        assert (
            client.post(
                url,
                params=params,
                headers=headers,
                json={"revision": page["revision"], "changes": [change()]},
            ).status_code
            == status
        )

    attempt(superuser_token_headers, 200)
    for write in (False, True):
        client.put(
            base + "/grants", headers=owner, json={"email": email, "can_write": write}
        ).raise_for_status()
        attempt(other, 200 if write else 403)
        key = client.post(
            base + "/keys", headers=owner, json={"name": "test", "can_write": write}
        ).json()
        attempt(bearer(key), 200 if write else 403)
    token = issue(client, owner, [base.rsplit("/", 1)[1]])
    attempt(bearer(token), 401)
    client.delete(T + token["id"], headers=owner)
    for table in ("plain", "sample"):
        assert not client.get(
            url, params={**params, "table": table}, headers=owner
        ).is_success
    for changes in ([change()] * 51, [change(note="x" * 1048576)]):
        assert client.post(
            url,
            params=params,
            headers=owner,
            json={"revision": page["revision"], "changes": changes},
        ).status_code in (413, 422)


def test_percent_names_and_page_limits(client, editor):
    headers, base, params = editor
    schema = params["schema"]
    url = base + "/edit-rows"
    params["table"] = "Sales %s"
    with engine.begin() as db:
        db.execute(
            text(f'CREATE TABLE {schema}."Sales %s" (id int primary key,"tax %" text)')
        )

    def page():
        return client.get(url, params=params, headers=headers)

    response = page()
    assert response.is_success, response.text
    revision = response.json()["revision"]

    def save(*changes):
        return client.post(
            url,
            params=params,
            headers=headers,
            json={"revision": revision, "changes": changes},
        )

    assert save(change(id="1", **{"tax %": "9%"})).is_success
    row = page().json()["rows"][0]
    assert save(change(row, **{"tax %": "0%"})).is_success
    assert page().json()["rows"][0]["cells"] == ["1", "0%"]
    with engine.begin() as db:
        db.execute(text(f'ALTER TABLE {schema}."Sales %s" ADD COLUMN extra text'))
    assert save(change(id="2")).status_code == 409
    with engine.begin() as db:
        db.execute(text(f"""UPDATE {schema}."Sales %s" SET extra=repeat('x',65537)"""))
    assert "too large" in page().text


def test_linked_rows_and_new_cascade(client, editor):
    headers, base, params = editor
    schema = params["schema"]
    url = base + "/edit-rows"

    def page():
        return client.get(url, headers=headers, params=params).json()

    def save(snapshot, **values):
        return client.post(
            url,
            headers=headers,
            params=params,
            json={
                "revision": snapshot["revision"],
                "changes": [change(snapshot["rows"][0], **values)],
            },
        )

    old = page()
    with engine.begin() as db:
        db.exec_driver_sql(f"""CREATE TABLE {schema}.lines (tenant int, item bigint,
        FOREIGN KEY (tenant,item) REFERENCES {schema}."Order items"
        ON DELETE CASCADE ON UPDATE SET NULL)""")
        db.exec_driver_sql(f"INSERT INTO {schema}.lines VALUES(1,1)")
    assert save(old).status_code == 409
    current = page()
    assert current["links"] == [
        {
            "table": f"{schema}.lines",
            "columns": ["tenant", "line id"],
            "on_delete": "cascade",
            "on_update": "set null",
        }
    ]
    assert save(current).is_success
    with engine.begin() as db:
        assert db.exec_driver_sql(f"SELECT count(*) FROM {schema}.lines").scalar() == 0


def test_page_order_after_update(client, editor):
    headers, base, params = editor
    schema = params["schema"]
    params["table"] = "pages"
    with engine.begin() as db:
        db.exec_driver_sql(
            f"CREATE TABLE {schema}.pages (id int, tenant int, note text, PRIMARY KEY(tenant,id))"
        )
        db.exec_driver_sql(
            f"INSERT INTO {schema}.pages SELECT i, mod(i,2), 'a' FROM generate_series(150,1,-1) i"
        )

    def pages(offset):
        preview = client.get(
            f"{base}/catalog/tables/{schema}/pages/rows",
            params={"offset": offset},
            headers=headers,
        ).json()
        snapshot = client.get(
            base + "/edit-rows", params={**params, "offset": offset}, headers=headers
        ).json()
        expected = (list(range(2, 151, 2)) + list(range(1, 151, 2)))[
            offset : offset + 100
        ]
        assert [r[0] for r in preview["rows"]] == expected
        assert [int(r["cells"][0]) for r in snapshot["rows"]] == expected
        return snapshot

    page = pages(0)
    assert client.post(
        base + "/edit-rows",
        headers=headers,
        params=params,
        json={
            "revision": page["revision"],
            "changes": [change(page["rows"][0], note="updated")],
        },
    ).is_success
    assert pages(0)["rows"][0]["cells"][2] == "updated"
    pages(100)


def test_carriage_returns(client, editor):
    headers, base, params = editor
    with engine.begin() as db:
        db.exec_driver_sql(
            f"""UPDATE {params["schema"]}."Order items" SET note=E'first\\r\\nsecond'"""
        )
    url = base + "/edit-rows"
    page = client.get(url, headers=headers, params=params).json()
    row = page["rows"][0]
    assert row["cells"][3] == "first\r\nsecond"

    def save(value):
        return client.post(
            url,
            headers=headers,
            params=params,
            json={"revision": page["revision"], "changes": [change(row, note=value)]},
        )

    assert "carriage return" in save("first\nsecond").text
    assert save(None).is_success


@pytest.mark.parametrize("code", ["57P01", "57P02", "57P03"])
def test_shutdown_during_commit(client, editor, monkeypatch, code):
    headers, base, params = editor
    url = base + "/edit-rows"
    page = client.get(url, headers=headers, params=params).json()
    original = psycopg.Connection.commit

    def shutdown(conn):
        original(conn)
        if conn.info.parameter_status("application_name") == "evil-connectors":
            raise psycopg.errors.lookup(code)()

    monkeypatch.setattr(psycopg.Connection, "commit", shutdown)
    result = client.post(
        url,
        headers=headers,
        params=params,
        json={"revision": page["revision"], "changes": [change(note="new")]},
    )
    assert (
        "outcome is unknown" in result.text and "Nothing was saved" not in result.text
    )


def test_links_across_partitions(client, editor):
    headers, base, params = editor
    schema = params["schema"]
    with engine.begin() as db:
        db.exec_driver_sql(f"SET LOCAL search_path TO {schema}")
        db.exec_driver_sql(
            "CREATE TABLE orders (id int PRIMARY KEY) PARTITION BY RANGE(id)"
        )
        db.exec_driver_sql("CREATE TABLE recent PARTITION OF orders DEFAULT")
        db.exec_driver_sql(
            "CREATE TABLE lines (id int REFERENCES orders ON UPDATE CASCADE)"
        )
        db.exec_driver_sql(
            "CREATE TABLE notes (id int REFERENCES recent ON DELETE SET DEFAULT)"
        )
    for table in ("orders", "recent"):
        page = client.get(
            base + "/edit-rows", params={**params, "table": table}, headers=headers
        )
        assert page.is_success, page.text
        assert {
            (link["table"], link["on_delete"], link["on_update"])
            for link in page.json()["links"]
        } == {
            (f"{schema}.lines", None, "cascade"),
            (f"{schema}.notes", "set default", None),
        }
