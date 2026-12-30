from uuid import uuid4

import pytest

from app.modules.connectors.adapters import (
    DRIVERS,
    ConnectionConfig,
    ObjectStorageAdapter,
    SQLAdapter,
    build_adapter,
)
from app.modules.connectors.configuration import prepare_connection
from app.modules.connectors.errors import InvalidConnection
from app.modules.connectors.models import Connector, ConnectorDriver
from app.modules.connectors.schemas import ConnectorTest, ConnectorUpdate


def test_registry_matches_adapter_protocols():
    assert set(DRIVERS) == set(ConnectorDriver)
    for driver, spec in DRIVERS.items():
        adapter = build_adapter(
            driver,
            ConnectionConfig(
                endpoint="https://storage.example",
                access_key_id="test",
                password="test",
            ),
        )
        assert spec.catalog == isinstance(adapter, SQLAdapter)
        assert spec.query == isinstance(adapter, (SQLAdapter, ObjectStorageAdapter))


@pytest.mark.parametrize(
    ("driver", "fields", "change"),
    [
        (
            "postgres",
            {"host": "db", "port": 5432, "username": "reader", "database": "reports"},
            {"host": "other"},
        ),
        ("redis", {"host": "cache", "port": 6379, "database": "0"}, {"port": 6380}),
        (
            "turso",
            {"endpoint": "libsql://one.example"},
            {"endpoint": "libsql://two.example"},
        ),
        (
            "s3",
            {"endpoint": "https://one.example", "access_key_id": "test"},
            {"endpoint": "https://two.example"},
        ),
    ],
)
def test_connection_probe_and_edit_share_secret_policy(driver, fields, change):
    existing = Connector(
        name="demo",
        owner_id=uuid4(),
        driver=driver,
        password_encrypted="saved",
        **fields,
    )
    edited = prepare_connection(ConnectorUpdate(name="renamed"), existing)
    assert edited == prepare_connection(
        ConnectorTest(driver=driver, **fields), existing
    )
    for body in [
        ConnectorUpdate(**change),
        ConnectorTest(driver=driver, **(fields | change)),
    ]:
        with pytest.raises(InvalidConnection):
            prepare_connection(body, existing)
        body.password = "new"
        assert prepare_connection(body, existing)[1].items() >= change.items()
