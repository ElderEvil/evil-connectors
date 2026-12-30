from uuid import uuid4

from app.core.config import settings
from tests.api.routes.test_connectors import _db_payload


def test_catalog_relationships(client, normal_user_token_headers, db):
    from tests.utils.user import authentication_token_from_email
    from tests.utils.utils import random_email

    h = normal_user_token_headers
    other = authentication_token_from_email(client=client, db=db, email=random_email())
    url = settings.API_V1_STR + "/connectors/"
    cid = client.post(url, headers=h, json=_db_payload(name=str(uuid4()))).json()["id"]
    endpoint = url + cid + "/catalog/relationships"
    assert (
        client.get(endpoint, headers=other, params={"schema": "public"}).status_code
        == 403
    )
    keys = client.get(endpoint, headers=h, params={"schema": "public"}).json()[
        "foreign_keys"
    ]
    assert any(
        k["table"] == "connector"
        and k["columns"] == ["owner_id"]
        and k["referenced_table"] == "user"
        for k in keys
    )
