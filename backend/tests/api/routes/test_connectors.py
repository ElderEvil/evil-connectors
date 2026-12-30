import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url
from sqlmodel import Session

from app.core.config import settings
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email, random_lower_string


def _db_payload(**overrides: object) -> dict[str, object]:
    url = make_url(str(settings.DATABASE_URL))
    payload: dict[str, object] = {
        "driver": "postgres",
        "host": url.host or "localhost",
        "port": url.port or 5432,
        "database": url.database or "app",
        "username": url.username or "postgres",
        "password": url.password,
    }
    payload.update(overrides)
    return payload


def _create_connector(
    client: TestClient,
    headers: dict[str, str],
    *,
    name: str | None = None,
    **overrides: object,
) -> dict[str, object]:
    payload = {
        "name": name or f"conn-{random_lower_string()[:8]}",
        **_db_payload(),
        **overrides,
    }
    response = client.post(
        f"{settings.API_V1_STR}/connectors/",
        headers=headers,
        json=payload,
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_connector_crud_and_soft_delete(
    client: TestClient, normal_user_token_headers: dict[str, str]
) -> None:
    headers = normal_user_token_headers
    name = f"conn-{random_lower_string()[:8]}"
    created = _create_connector(client, headers, name=name)

    assert created["name"] == name
    assert created["driver"] == "postgres"
    assert created["has_password"] is True
    assert "password" not in created
    assert "password_encrypted" not in created
    assert uuid.UUID(str(created["id"]))

    listed = client.get(
        f"{settings.API_V1_STR}/connectors/",
        headers=headers,
        params={"skip": 0, "limit": 100},
    )
    assert listed.status_code == 200
    listed_body = listed.json()
    assert any(item["id"] == created["id"] for item in listed_body["data"])
    assert listed_body["count"] >= 1

    fetched = client.get(
        f"{settings.API_V1_STR}/connectors/{created['id']}",
        headers=headers,
    )
    assert fetched.status_code == 200
    assert fetched.json()["name"] == name

    assert (
        client.put(
            f"{settings.API_V1_STR}/connectors/{created['id']}",
            headers=headers,
            json={"port": 5433},
        ).status_code
        == 422
    )
    updated = client.put(
        f"{settings.API_V1_STR}/connectors/{created['id']}",
        headers=headers,
        json={
            "name": f"{name}-renamed",
            "port": 5433,
            "password": _db_payload()["password"],
        },
    )
    assert updated.status_code == 200
    updated_body = updated.json()
    assert updated_body["name"] == f"{name}-renamed"
    assert updated_body["port"] == 5433
    assert updated_body["has_password"] is True

    deleted = client.delete(
        f"{settings.API_V1_STR}/connectors/{created['id']}",
        headers=headers,
    )
    assert deleted.status_code == 200
    assert deleted.json()["msg"] == "Connector deleted successfully"

    missing = client.get(
        f"{settings.API_V1_STR}/connectors/{created['id']}",
        headers=headers,
    )
    assert missing.status_code == 404


def test_connector_name_is_unique_per_owner(
    client: TestClient, normal_user_token_headers: dict[str, str]
) -> None:
    headers = normal_user_token_headers
    name = f"dup-{random_lower_string()[:8]}"
    _create_connector(client, headers, name=name)
    payload = {"name": name.upper(), **_db_payload()}
    response = client.post(
        f"{settings.API_V1_STR}/connectors/",
        headers=headers,
        json=payload,
    )
    assert response.status_code == 409


def test_connector_is_private_to_owner(
    client: TestClient,
    normal_user_token_headers: dict[str, str],
    db: Session,
) -> None:
    connector = _create_connector(client, normal_user_token_headers)
    other_headers = authentication_token_from_email(
        client=client,
        email=random_email(),
        db=db,
    )

    forbidden = client.get(
        f"{settings.API_V1_STR}/connectors/{connector['id']}",
        headers=other_headers,
    )
    assert forbidden.status_code == 403

    other_list = client.get(
        f"{settings.API_V1_STR}/connectors/",
        headers=other_headers,
    )
    assert other_list.status_code == 200
    assert all(item["id"] != connector["id"] for item in other_list.json()["data"])

    denied_query = client.post(
        f"{settings.API_V1_STR}/connectors/{connector['id']}/query",
        headers=other_headers,
        json={"sql": "SELECT 1"},
    )
    assert denied_query.status_code == 403


def test_test_connection_unsaved_and_saved(
    client: TestClient, normal_user_token_headers: dict[str, str]
) -> None:
    headers = normal_user_token_headers
    ok_response = client.post(
        f"{settings.API_V1_STR}/connectors/test",
        headers=headers,
        json=_db_payload(),
    )
    assert ok_response.status_code == 200
    ok_body = ok_response.json()
    assert ok_body["ok"] is True
    assert "PostgreSQL" in (ok_body["server_version"] or "")
    assert ok_body["latency_ms"] is not None

    bad_response = client.post(
        f"{settings.API_V1_STR}/connectors/test",
        headers=headers,
        json=_db_payload(port=1),
    )
    assert bad_response.status_code == 200
    assert bad_response.json()["ok"] is False

    connector = _create_connector(client, headers)
    saved = client.post(
        f"{settings.API_V1_STR}/connectors/{connector['id']}/test",
        headers=headers,
    )
    assert saved.status_code == 200
    assert saved.json()["ok"] is True

    edit_test = client.post(
        f"{settings.API_V1_STR}/connectors/test",
        headers=headers,
        json={
            "connector_id": connector["id"],
            **_db_payload(password=None),
        },
    )
    assert edit_test.status_code == 200
    assert edit_test.json()["ok"] is True


def test_catalog_browse_and_table_rows(
    client: TestClient, normal_user_token_headers: dict[str, str]
) -> None:
    headers = normal_user_token_headers
    connector = _create_connector(client, headers)

    schemas = client.get(
        f"{settings.API_V1_STR}/connectors/{connector['id']}/catalog/schemas",
        headers=headers,
    )
    assert schemas.status_code == 200
    assert "public" in schemas.json()["schemas"]

    tables = client.get(
        f"{settings.API_V1_STR}/connectors/{connector['id']}/catalog/tables",
        headers=headers,
        params={"schema": "public"},
    )
    assert tables.status_code == 200
    table_names = {table["name"] for table in tables.json()["tables"]}
    assert "item" in table_names

    columns = client.get(
        f"{settings.API_V1_STR}/connectors/{connector['id']}/catalog/tables/public/item/columns",
        headers=headers,
    )
    assert columns.status_code == 200
    columns_body = columns.json()["columns"]
    by_name = {column["name"]: column for column in columns_body}
    assert by_name["id"]["is_primary_key"] is True
    assert by_name["title"]["nullable"] is False

    rows = client.get(
        f"{settings.API_V1_STR}/connectors/{connector['id']}/catalog/tables/public/item/rows",
        headers=headers,
        params={"limit": 10, "offset": 0},
    )
    assert rows.status_code == 200
    rows_body = rows.json()
    assert "title" in rows_body["columns"]
    assert rows_body["limit"] == 10
    assert rows_body["offset"] == 0
    assert isinstance(rows_body["rows"], list)

    missing_table = client.get(
        f"{settings.API_V1_STR}/connectors/{connector['id']}/catalog/tables/public/does_not_exist/rows",
        headers=headers,
    )
    assert missing_table.status_code == 400


def test_sql_console_read_only_and_limits(
    client: TestClient, normal_user_token_headers: dict[str, str]
) -> None:
    headers = normal_user_token_headers
    connector = _create_connector(client, headers)
    query_url = f"{settings.API_V1_STR}/connectors/{connector['id']}/query"

    result = client.post(
        query_url,
        headers=headers,
        json={"sql": "SELECT 1 AS answer, 'evil' AS label"},
    )
    assert result.status_code == 200
    body = result.json()
    assert body["columns"] == ["answer", "label"]
    assert body["rows"] == [[1, "evil"]]
    assert body["row_count"] == 1
    assert body["truncated"] is False
    assert body["duration_ms"] >= 0

    truncated = client.post(
        query_url,
        headers=headers,
        json={"sql": "SELECT generate_series(1, 10) AS n", "max_rows": 5},
    )
    assert truncated.status_code == 200
    assert truncated.json()["row_count"] == 5
    assert truncated.json()["truncated"] is True

    multiple = client.post(
        query_url,
        headers=headers,
        json={"sql": "SELECT 1; SELECT 2"},
    )
    assert multiple.status_code == 400

    write = client.post(
        query_url,
        headers=headers,
        json={"sql": "CREATE TABLE zz_should_not_exist (id int)"},
    )
    assert write.status_code == 400

    delete = client.post(
        query_url,
        headers=headers,
        json={"sql": "DELETE FROM item"},
    )
    assert delete.status_code == 400


def test_connector_validation_by_driver(
    client: TestClient, normal_user_token_headers: dict[str, str]
) -> None:
    headers = normal_user_token_headers

    missing_path = client.post(
        f"{settings.API_V1_STR}/connectors/",
        headers=headers,
        json={"name": "sqlite-missing-path", "driver": "sqlite"},
    )
    assert missing_path.status_code == 422

    missing_host = client.post(
        f"{settings.API_V1_STR}/connectors/",
        headers=headers,
        json={
            "name": "postgres-missing-host",
            "driver": "postgres",
            "database": "app",
            "username": "postgres",
        },
    )
    assert missing_host.status_code == 422

    in_memory = client.post(
        f"{settings.API_V1_STR}/connectors/",
        headers=headers,
        json={"name": "memory", "driver": "duckdb", "path": ":memory:"},
    )
    assert in_memory.status_code == 422

    case_insensitive = _create_connector(client, headers, driver="POSTGRES", port=None)
    assert case_insensitive["driver"] == "postgres"
    assert case_insensitive["port"] == 5432


def test_postgres_write_and_ddl_path(
    client: TestClient, normal_user_token_headers: dict[str, str]
) -> None:
    headers = normal_user_token_headers
    connector = _create_connector(client, headers)
    base = f"{settings.API_V1_STR}/connectors/{connector['id']}"
    table = f"zz_write_test_{random_lower_string()[:10]}"

    try:
        create = client.post(
            f"{base}/execute",
            headers=headers,
            json={
                "sql": (
                    f"CREATE TABLE {table} (id serial PRIMARY KEY, label text NOT NULL)"
                )
            },
        )
        assert create.status_code == 200, create.text
        assert create.json()["command"] == "CREATE"

        inserted = client.post(
            f"{base}/execute",
            headers=headers,
            json={"sql": (f"INSERT INTO {table} (label) VALUES ('alpha'), ('beta')")},
        )
        assert inserted.status_code == 200
        assert inserted.json()["command"] == "INSERT"
        assert inserted.json()["affected_rows"] == 2

        selected = client.post(
            f"{base}/query",
            headers=headers,
            json={
                "sql": f"SELECT label FROM {table} ORDER BY id",
            },
        )
        assert selected.status_code == 200
        assert selected.json()["rows"] == [["alpha"], ["beta"]]

        updated = client.post(
            f"{base}/execute",
            headers=headers,
            json={"sql": (f"UPDATE {table} SET label = 'beta2' WHERE label = 'beta'")},
        )
        assert updated.status_code == 200
        assert updated.json()["affected_rows"] == 1

        prevented = client.post(
            f"{base}/query",
            headers=headers,
            json={"sql": f"DELETE FROM {table}"},
        )
        assert prevented.status_code == 400

        multiple = client.post(
            f"{base}/execute",
            headers=headers,
            json={"sql": f"SELECT 1; DROP TABLE {table}"},
        )
        assert multiple.status_code == 400
    finally:
        client.post(
            f"{base}/execute",
            headers=headers,
            json={"sql": f"DROP TABLE IF EXISTS {table}"},
        )


def test_sqlite_connector_read_write_catalog(
    client: TestClient,
    normal_user_token_headers: dict[str, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers = normal_user_token_headers
    monkeypatch.setattr(settings, "CONNECTOR_FILE_ROOT", tmp_path)
    path = "app.sqlite"
    response = client.post(
        f"{settings.API_V1_STR}/connectors/",
        headers=headers,
        json={
            "name": f"sqlite-{random_lower_string()[:8]}",
            "driver": "sqlite",
            "path": str(path),
        },
    )
    assert response.status_code == 200, response.text
    connector = response.json()
    assert connector["driver"] == "sqlite"
    assert connector["path"] == str(path)
    assert connector["host"] is None
    assert connector["has_password"] is False
    base = f"{settings.API_V1_STR}/connectors/{connector['id']}"

    tested = client.post(f"{base}/test", headers=headers)
    assert tested.status_code == 200
    assert tested.json()["ok"] is True
    assert (tested.json()["server_version"] or "").startswith("SQLite")

    created = client.post(
        f"{base}/execute",
        headers=headers,
        json={
            "sql": (
                "CREATE TABLE notes "
                "(id INTEGER PRIMARY KEY, title TEXT NOT NULL, done INTEGER DEFAULT 0)"
            )
        },
    )
    assert created.status_code == 200, created.text
    assert created.json()["command"] == "CREATE"

    inserted = client.post(
        f"{base}/execute",
        headers=headers,
        json={
            "sql": "INSERT INTO notes (title) VALUES ('one'), ('two')",
        },
    )
    assert inserted.status_code == 200
    assert inserted.json()["affected_rows"] == 2

    queried = client.post(
        f"{base}/query",
        headers=headers,
        json={"sql": "SELECT id, title FROM notes ORDER BY id"},
    )
    assert queried.status_code == 200
    assert queried.json()["rows"] == [[1, "one"], [2, "two"]]

    written = client.post(
        f"{base}/execute",
        headers=headers,
        json={"sql": "INSERT INTO notes (title) VALUES ('three')"},
    )
    assert written.status_code == 200
    assert written.json()["affected_rows"] == 1

    blocked = client.post(
        f"{base}/query",
        headers=headers,
        json={"sql": "INSERT INTO notes (title) VALUES ('blocked')"},
    )
    assert blocked.status_code == 400

    multiple = client.post(
        f"{base}/execute",
        headers=headers,
        json={"sql": "SELECT 1; SELECT 2"},
    )
    assert multiple.status_code == 400

    schemas = client.get(f"{base}/catalog/schemas", headers=headers)
    assert schemas.status_code == 200
    assert schemas.json()["schemas"] == ["main"]

    tables = client.get(
        f"{base}/catalog/tables",
        headers=headers,
        params={"schema": "main"},
    )
    assert tables.status_code == 200
    assert tables.json()["tables"] == [
        {"schema_name": "main", "name": "notes", "kind": "table"}
    ]

    columns = client.get(
        f"{base}/catalog/tables/main/notes/columns",
        headers=headers,
    )
    assert columns.status_code == 200
    by_name = {column["name"]: column for column in columns.json()["columns"]}
    assert by_name["id"]["is_primary_key"] is True
    assert by_name["title"]["nullable"] is False

    rows = client.get(
        f"{base}/catalog/tables/main/notes/rows",
        headers=headers,
        params={"limit": 2, "offset": 0},
    )
    assert rows.status_code == 200
    assert rows.json()["columns"] == ["id", "title", "done"]
    assert rows.json()["row_count"] == 2
    assert rows.json()["truncated"] is True

    returning = client.post(
        f"{base}/execute",
        headers=headers,
        json={
            "sql": (
                "INSERT INTO notes (title) "
                "WITH RECURSIVE seq(n) AS (VALUES(1) UNION ALL "
                "SELECT n+1 FROM seq WHERE n < 502) "
                "SELECT 'extra' FROM seq RETURNING id"
            )
        },
    )
    assert returning.status_code == 200, returning.text
    assert returning.json()["truncated"] is True
    assert returning.json()["row_count"] == 500
    assert returning.json()["affected_rows"] == 502
    persisted = client.post(
        f"{base}/query",
        headers=headers,
        json={"sql": "SELECT count(*) FROM notes WHERE title = 'extra'"},
    )
    assert persisted.json()["rows"] == [[502]]


def test_duckdb_connector_read_write_catalog(
    client: TestClient,
    normal_user_token_headers: dict[str, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers = normal_user_token_headers
    monkeypatch.setattr(settings, "CONNECTOR_FILE_ROOT", tmp_path)
    path = "analytics.duckdb"
    response = client.post(
        f"{settings.API_V1_STR}/connectors/",
        headers=headers,
        json={
            "name": f"duckdb-{random_lower_string()[:8]}",
            "driver": "duckdb",
            "path": str(path),
        },
    )
    assert response.status_code == 200, response.text
    connector = response.json()
    assert connector["driver"] == "duckdb"
    assert connector["path"] == str(path)
    base = f"{settings.API_V1_STR}/connectors/{connector['id']}"

    tested = client.post(f"{base}/test", headers=headers)
    assert tested.status_code == 200
    assert tested.json()["ok"] is True
    assert (tested.json()["server_version"] or "").startswith("DuckDB")

    created = client.post(
        f"{base}/execute",
        headers=headers,
        json={
            "sql": (
                "CREATE TABLE metrics "
                "(id INTEGER PRIMARY KEY, name VARCHAR NOT NULL, score DOUBLE DEFAULT 1.0)"
            )
        },
    )
    assert created.status_code == 200, created.text
    assert created.json()["command"] == "CREATE"

    inserted = client.post(
        f"{base}/execute",
        headers=headers,
        json={
            "sql": "INSERT INTO metrics (id, name, score) VALUES (1, 'a', 1.5), (2, 'b', 2.5)",
        },
    )
    assert inserted.status_code == 200
    assert inserted.json()["command"] == "INSERT"

    queried = client.post(
        f"{base}/query",
        headers=headers,
        json={"sql": "SELECT id, name, score FROM metrics ORDER BY id"},
    )
    assert queried.status_code == 200
    assert queried.json()["rows"] == [[1, "a", 1.5], [2, "b", 2.5]]

    blocked = client.post(
        f"{base}/query",
        headers=headers,
        json={"sql": "INSERT INTO metrics (id, name) VALUES (3, 'c')"},
    )
    assert blocked.status_code == 400

    multiple = client.post(
        f"{base}/execute",
        headers=headers,
        json={"sql": "SELECT 1; SELECT 2"},
    )
    assert multiple.status_code == 400

    schemas = client.get(f"{base}/catalog/schemas", headers=headers)
    assert schemas.status_code == 200
    assert "main" in schemas.json()["schemas"]

    tables = client.get(
        f"{base}/catalog/tables",
        headers=headers,
        params={"schema": "main"},
    )
    assert tables.status_code == 200
    assert tables.json()["tables"] == [
        {"schema_name": "main", "name": "metrics", "kind": "table"}
    ]

    columns = client.get(
        f"{base}/catalog/tables/main/metrics/columns",
        headers=headers,
    )
    assert columns.status_code == 200
    by_name = {column["name"]: column for column in columns.json()["columns"]}
    assert by_name["id"]["is_primary_key"] is True
    assert by_name["name"]["nullable"] is False
    assert by_name["score"]["nullable"] is True

    rows = client.get(
        f"{base}/catalog/tables/main/metrics/rows",
        headers=headers,
        params={"limit": 10, "offset": 0},
    )
    assert rows.status_code == 200
    assert rows.json()["row_count"] == 2
    assert rows.json()["truncated"] is False
