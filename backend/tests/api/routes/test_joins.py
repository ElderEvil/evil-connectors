from uuid import uuid4

from app.core.config import settings
from tests.api.routes.test_connectors import _db_payload
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email


def test_join(client, db, normal_user_token_headers):
    headers = normal_user_token_headers
    root = settings.API_V1_STR

    def create(h):
        return client.post(
            root + "/connectors/", headers=h, json=_db_payload(name=str(uuid4()))
        ).json()["id"]

    first = create(headers)
    second = create(headers)
    other = authentication_token_from_email(client=client, db=db, email=random_email())
    hidden = create(other)
    a = {"connector_id": first, "alias": "a", "sql": "SELECT 1 id, 'Ada' AS person"}
    b = {
        "connector_id": second,
        "alias": "b",
        "sql": "SELECT 1 id, 42 AS total UNION ALL SELECT 2, 0",
    }

    def run(sql="SELECT person,total FROM a JOIN b USING(id)", **override):
        return client.post(
            root + "/joins/",
            headers=headers,
            json={"sources": [a, {**b, **override}], "sql": sql, "max_rows": 1},
        )

    result = run()
    assert result.is_success, result.text
    assert result.json()["rows"] == [["Ada", 42]]
    assert run("SELECT * FROM b").json()["truncated"]
    assert run(connector_id=hidden).status_code in (403, 404)
    assert run(alias="A").status_code == 422
    assert run(alias="unsafe;").status_code == 422
    assert run("SELECT * FROM read_csv('missing.csv')").status_code == 422
    assert not run("DELETE FROM a").is_success
    for query in (
        "SELECT generate_series(1,2001) AS id",
        "SELECT 1 id,2 id",
        "DELETE FROM t",
    ):
        b["sql"] = query
        assert not run().is_success
