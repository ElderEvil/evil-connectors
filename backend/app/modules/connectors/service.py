import re
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from evillab_kit import MessageResponse, Pagination

from app.core.config import settings
from app.core.crypto import decrypt_secret, encrypt_secret
from app.modules.connectors.adapters import (
    AdapterError,
    ConnectionConfig,
    KeyValueAdapter,
    ObjectStorageAdapter,
    SourceAdapter,
    SQLAdapter,
    build_adapter,
)
from app.modules.connectors.errors import (
    AccessDenied,
    ConnectorNotFound,
    DuplicateName,
    InvalidConnection,
)
from app.modules.connectors.files import database_path, file_name
from app.modules.connectors.models import Connector, ConnectorDriver
from app.modules.connectors.repository import ConnectorRepository
from app.modules.connectors.schemas import (
    CatalogColumnsPublic,
    CatalogSchemasPublic,
    CatalogTablesPublic,
    ConnectionTestResult,
    ConnectorCreate,
    ConnectorPublic,
    ConnectorsPublic,
    ConnectorTest,
    ConnectorUpdate,
    Relationships,
    TableRowsResult,
)
from app.modules.permissions.policy import Rights, rights_for
from app.modules.permissions.service import AccessService
from app.shared.principal import Principal


def _normalize_connection(
    driver: ConnectorDriver,
    *,
    host: str | None,
    port: int | None,
    database: str | None,
    username: str | None,
    sslmode: str | None,
    path: str | None,
    endpoint: str | None,
    region: str | None,
    access_key_id: str | None,
) -> dict[str, Any]:
    driver = ConnectorDriver(driver)
    if driver is ConnectorDriver.TURSO:
        url = (endpoint or "").strip().removesuffix("/")
        try:
            parsed = urlsplit(url)
            valid = (
                parsed.hostname
                and parsed.port != 0
                and re.fullmatch(r"[a-zA-Z0-9.-]+(?::[0-9]+)?", parsed.netloc)
                and not re.search(r"[\\\s?#]", url)
                and not parsed.path
                and (
                    parsed.scheme in {"https", "libsql"}
                    or (
                        parsed.scheme == "http"
                        and parsed.hostname in {"localhost", "127.0.0.1"}
                    )
                )
            )
        except ValueError:
            valid = False
        if not valid:
            raise InvalidConnection(
                "Use a libsql:// or HTTPS database URL without credentials, paths or query parameters. HTTP is only allowed on loopback."
            )
        return {
            "endpoint": url,
            "region": None,
            "access_key_id": None,
            "path": None,
            "host": None,
            "port": None,
            "database": None,
            "username": None,
            "sslmode": None,
        }
    if driver is ConnectorDriver.S3:
        url = (endpoint or "").strip().rstrip("/")
        try:
            parsed = urlsplit(url)
            valid = (
                parsed.scheme in {"http", "https"}
                and parsed.hostname
                and parsed.username is None
                and not parsed.path
                and not parsed.query
                and not parsed.fragment
                and parsed.port != 0
                and not re.search(r"[\\\s?#]", url)
            )
        except ValueError:
            valid = False
        if not valid:
            raise InvalidConnection(
                "Use an HTTP or HTTPS endpoint without credentials, path or query"
            )
        area = (region or "us-east-1").strip()
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,63}", area):
            raise InvalidConnection("Invalid storage region")
        access = (access_key_id or "").strip()
        if not access or re.search(r"[\s/]", access):
            raise InvalidConnection("Enter an access key ID")
        return {
            "endpoint": url,
            "region": area,
            "access_key_id": access,
            "path": None,
            "host": None,
            "port": None,
            "database": None,
            "username": None,
            "sslmode": None,
        }
    no_storage = {"endpoint": None, "region": None, "access_key_id": None}
    ports = {
        ConnectorDriver.POSTGRES: 5432,
        ConnectorDriver.REDIS: 6379,
        ConnectorDriver.CLICKHOUSE: 8443 if sslmode == "verify-full" else 8123,
        ConnectorDriver.MYSQL: 3306,
        ConnectorDriver.MARIADB: 3306,
    }
    if driver in ports:
        if driver != ConnectorDriver.POSTGRES and sslmode not in (
            None,
            "",
            "verify-full",
            "disable",
        ):
            raise InvalidConnection("Choose verify-full or disable for TLS")
        host_value = (host or "").strip()
        database_value = (database or "").strip()
        username_value = (username or "").strip()
        if not host_value:
            raise InvalidConnection(
                "Host is required for this server",
            )
        if driver == ConnectorDriver.REDIS:
            database_value = database_value or "0"
            if (
                not re.fullmatch(r"[0-9]{1,10}", database_value)
                or int(database_value) > 2147483647
            ):
                raise InvalidConnection("Enter a non-negative Redis database index")
            database_value = str(int(database_value))
        if not database_value:
            raise InvalidConnection(
                "Database is required for this server",
            )
        if not username_value and driver != ConnectorDriver.REDIS:
            raise InvalidConnection(
                "Username is required for this server",
            )
        return {
            **no_storage,
            "host": host_value,
            "port": port or ports[driver],
            "database": database_value,
            "username": username_value or None,
            "sslmode": (sslmode or "").strip() or None,
            "path": None,
        }

    path_value = file_name(path)
    return {
        **no_storage,
        "host": None,
        "port": None,
        "database": None,
        "username": None,
        "sslmode": None,
        "path": path_value,
    }


def _check_turso(
    driver: ConnectorDriver,
    endpoint: str | None,
    token: str | None,
    existing: Connector | None = None,
) -> None:
    if (
        existing
        and existing.driver != driver
        and ConnectorDriver.TURSO in (existing.driver, driver)
    ):
        raise InvalidConnection("Create a separate Turso connection")
    if driver != ConnectorDriver.TURSO:
        return
    if (
        token is None
        and existing
        and endpoint == existing.endpoint
        and existing.password_encrypted
    ):
        return
    if not token or not re.fullmatch(r"[!-~]+", token):
        raise InvalidConnection("Enter the database auth token for this Turso endpoint")


def _password_for_connector(connector: Connector) -> str | None:
    if not connector.password_encrypted:
        return None
    try:
        return decrypt_secret(connector.password_encrypted)
    except ValueError as exc:
        raise AdapterError(str(exc)) from exc


def _config_from_connector(connector: Connector) -> ConnectionConfig:
    return ConnectionConfig(
        endpoint=connector.endpoint,
        region=connector.region,
        access_key_id=connector.access_key_id,
        host=connector.host,
        port=connector.port,
        database=connector.database,
        username=connector.username,
        password=_password_for_connector(connector),
        sslmode=connector.sslmode,
        path=database_path(connector.owner_id, connector.path)
        if connector.driver in (ConnectorDriver.SQLITE, ConnectorDriver.DUCKDB)
        else None,
    )


def _adapter_for(connector: Connector) -> SourceAdapter:
    return build_adapter(
        ConnectorDriver(connector.driver),
        _config_from_connector(connector),
    )


@dataclass
class ConnectorService:
    repository: ConnectorRepository
    principal: Principal

    def _rights(self, connector: Connector) -> Rights:
        actor = self.principal
        grant = None
        if (
            actor.key_connector_id is None
            and not actor.is_superuser
            and actor.user_id != connector.owner_id
        ):
            grant = self.repository.grant(connector.id, actor.user_id)
        return rights_for(actor, connector, grant)

    def _public(self, connector: Connector) -> ConnectorPublic:
        rights = self._rights(connector)
        return ConnectorPublic.model_validate(
            connector,
            update={
                "has_password": bool(connector.password_encrypted),
                "access_key_id": connector.access_key_id if rights.manage else None,
                "assistant_enabled": connector.driver
                not in (ConnectorDriver.S3, ConnectorDriver.REDIS)
                and settings.AI_ENABLED
                and self.principal.key_connector_id is None,
                "can_write": rights.write,
                "can_manage": rights.manage,
            },
        )

    def _get(
        self, connector_id: uuid.UUID, *, manage: bool = False, write: bool = False
    ) -> Connector:
        if self.principal.key_connector_id not in (None, connector_id):
            raise AccessDenied("Not enough permissions")
        connector = self.repository.get(connector_id)
        if connector is None:
            raise ConnectorNotFound("Connector not found")
        rights = self._rights(connector)
        if (manage and not rights.manage) or (write and not rights.write):
            raise AccessDenied("Not enough permissions")
        return connector

    def access(self, connector_id: uuid.UUID) -> AccessService:
        return AccessService(
            self.repository.session, self._get(connector_id, manage=True)
        )

    def query_adapter_for(
        self, connector_id: uuid.UUID
    ) -> SQLAdapter | ObjectStorageAdapter:
        adapter = _adapter_for(self._get(connector_id))
        if not isinstance(adapter, (SQLAdapter, ObjectStorageAdapter)):
            raise InvalidConnection("This connector does not support queries")
        return adapter

    def adapter_for(
        self, connector_id: uuid.UUID, *, write: bool = False
    ) -> SQLAdapter:
        connector = self._get(connector_id, write=write)
        if connector.driver == ConnectorDriver.S3:
            raise InvalidConnection(
                "Object storage supports read-only queries without a database catalog"
            )
        adapter = _adapter_for(connector)
        if not isinstance(adapter, SQLAdapter):
            raise InvalidConnection("This connector does not support SQL")
        return adapter

    def key_value_for(
        self, connector_id: uuid.UUID, *, write: bool = False
    ) -> KeyValueAdapter:
        connector = self._get(connector_id, write=write)
        adapter = _adapter_for(connector)
        if not isinstance(adapter, KeyValueAdapter):
            raise InvalidConnection("This connector does not support key operations")
        return adapter

    def storage_for(
        self, connector_id: uuid.UUID, *, write: bool = False
    ) -> ObjectStorageAdapter:
        connector = self._get(connector_id, write=write)
        if connector.driver != ConnectorDriver.S3:
            raise InvalidConnection("This connector does not support object storage")
        adapter = _adapter_for(connector)
        if not isinstance(adapter, ObjectStorageAdapter):
            raise InvalidConnection("This connector does not support object storage")
        return adapter

    def _require_session(self) -> None:
        if self.principal.key_connector_id is not None:
            raise AccessDenied("Sign in to manage connections")

    def _save(self, connector: Connector) -> ConnectorPublic:
        self.repository.save(connector)
        self.repository.session.commit()
        self.repository.session.refresh(connector)
        return self._public(connector)

    def read_connectors(
        self,
        pagination: Pagination,
    ) -> ConnectorsPublic:
        if self.principal.key_connector_id is not None:
            connector = self.read_connector(self.principal.key_connector_id)
            return ConnectorsPublic(
                data=[] if pagination.skip else [connector], count=1
            )
        owner = None if self.principal.is_superuser else self.principal.user_id
        connectors, count = self.repository.page(owner, pagination)
        return ConnectorsPublic(
            data=[self._public(connector) for connector in connectors],
            count=count,
        )

    def create_connector(
        self,
        connector_in: ConnectorCreate,
    ) -> ConnectorPublic:
        self._require_session()
        if self.repository.name_exists(self.principal.user_id, connector_in.name):
            raise DuplicateName(
                f"A connector named '{connector_in.name}' already exists"
            )
        normalized = _normalize_connection(
            connector_in.driver,
            host=connector_in.host,
            port=connector_in.port,
            database=connector_in.database,
            username=connector_in.username,
            sslmode=connector_in.sslmode,
            path=connector_in.path,
            endpoint=connector_in.endpoint,
            region=connector_in.region,
            access_key_id=connector_in.access_key_id,
        )
        _check_turso(connector_in.driver, normalized["endpoint"], connector_in.password)
        if connector_in.driver == ConnectorDriver.S3 and not connector_in.password:
            raise InvalidConnection("Secret key is required")
        connector = Connector(
            name=connector_in.name,
            driver=connector_in.driver,
            owner_id=self.principal.user_id,
            password_encrypted=(
                encrypt_secret(connector_in.password) if connector_in.password else None
            ),
            **normalized,
        )
        return self._save(connector)

    def test_connector_connection(
        self,
        test_in: ConnectorTest,
    ) -> ConnectionTestResult:
        self._require_session()
        owner_id = self.principal.user_id
        password = test_in.password
        if test_in.connector_id is not None:
            connector = self._get(test_in.connector_id, manage=True)
            owner_id = connector.owner_id
            if connector.driver != test_in.driver and ConnectorDriver.REDIS in (
                connector.driver,
                test_in.driver,
            ):
                raise InvalidConnection("Create a separate Redis connection")
            if connector.driver != test_in.driver and ConnectorDriver.S3 in (
                connector.driver,
                test_in.driver,
            ):
                raise InvalidConnection(
                    "Create a separate connection for a different storage type"
                )
            try:
                password = password or _password_for_connector(connector)
            except AdapterError as exc:
                return ConnectionTestResult(ok=False, message=str(exc))
        normalized = _normalize_connection(
            test_in.driver,
            host=test_in.host,
            port=test_in.port,
            database=test_in.database,
            username=test_in.username,
            sslmode=test_in.sslmode,
            path=test_in.path,
            endpoint=test_in.endpoint,
            region=test_in.region,
            access_key_id=test_in.access_key_id,
        )
        if (
            test_in.connector_id
            and password
            and not test_in.password
            and (
                connector.driver != test_in.driver
                or connector.host != normalized["host"]
                or connector.port != normalized["port"]
            )
        ):
            raise InvalidConnection("Re-enter the password when changing servers")
        _check_turso(
            test_in.driver,
            normalized["endpoint"],
            test_in.password or None,
            connector if test_in.connector_id else None,
        )
        if test_in.driver == ConnectorDriver.S3:
            if not password:
                raise InvalidConnection("Secret key is required")
            if (
                test_in.connector_id
                and not test_in.password
                and normalized["endpoint"] != connector.endpoint
            ):
                raise InvalidConnection(
                    "Re-enter the secret key when changing endpoints"
                )
        config = ConnectionConfig(
            endpoint=normalized["endpoint"],
            region=normalized["region"],
            access_key_id=normalized["access_key_id"],
            host=normalized["host"],
            port=normalized["port"],
            database=normalized["database"],
            username=normalized["username"],
            password=password or None,
            sslmode=normalized["sslmode"],
            path=database_path(owner_id, normalized["path"])
            if normalized["path"]
            else None,
        )
        adapter = build_adapter(test_in.driver, config)
        return adapter.test_connection()

    def read_connector(
        self,
        connector_id: uuid.UUID,
    ) -> ConnectorPublic:
        connector = self._get(connector_id)
        return self._public(connector)

    def update_connector(
        self,
        connector_id: uuid.UUID,
        connector_in: ConnectorUpdate,
    ) -> ConnectorPublic:
        connector = self._get(connector_id, manage=True)
        fields_set = connector_in.model_fields_set
        update_dict = connector_in.model_dump(
            exclude_unset=True,
            exclude={
                "password",
                "driver",
                "host",
                "port",
                "database",
                "username",
                "sslmode",
                "path",
                "endpoint",
                "region",
                "access_key_id",
            },
        )
        if "name" in update_dict and update_dict["name"] is not None:
            name = update_dict["name"]
            if self.repository.name_exists(connector.owner_id, name, connector.id):
                raise DuplicateName(f"A connector named '{name}' already exists")
        driver = (
            connector_in.driver
            if "driver" in fields_set and connector_in.driver is not None
            else connector.driver
        )

        def merged(field: str) -> Any:
            if field in fields_set:
                return getattr(connector_in, field)
            return getattr(connector, field)

        normalized = _normalize_connection(
            driver,
            host=merged("host"),
            port=merged("port"),
            database=merged("database"),
            username=merged("username"),
            sslmode=merged("sslmode"),
            path=merged("path"),
            endpoint=merged("endpoint"),
            region=merged("region"),
            access_key_id=merged("access_key_id"),
        )
        _check_turso(
            driver,
            normalized["endpoint"],
            (connector_in.password or "") if "password" in fields_set else None,
            connector,
        )
        if connector.driver != driver and ConnectorDriver.REDIS in (
            connector.driver,
            driver,
        ):
            raise InvalidConnection("Create a separate Redis connection")
        if connector.driver != driver and ConnectorDriver.S3 in (
            driver,
            connector.driver,
        ):
            raise InvalidConnection(
                "Create a separate connection for a different storage type"
            )
        if (
            driver == ConnectorDriver.S3
            and not connector_in.password
            and (
                "password" in fields_set or connector.endpoint != normalized["endpoint"]
            )
        ):
            raise InvalidConnection("Re-enter the secret key when changing endpoints")
        connector.sqlmodel_update(update_dict)
        if (
            connector.password_encrypted
            and "password" not in fields_set
            and (
                connector.driver != driver
                or connector.host != normalized["host"]
                or connector.port != normalized["port"]
            )
        ):
            raise InvalidConnection("Re-enter the password when changing servers")
        connector.driver = driver
        for key, value in normalized.items():
            setattr(connector, key, value)
        if "password" in fields_set:
            password = connector_in.password
            connector.password_encrypted = (
                encrypt_secret(password) if password else None
            )
        return self._save(connector)

    def delete_connector(
        self,
        connector_id: uuid.UUID,
    ) -> MessageResponse:
        connector = self._get(connector_id, manage=True)
        connector.soft_delete()
        self.repository.save(connector)
        self.repository.session.commit()
        return MessageResponse(msg="Connector deleted successfully")

    def test_saved_connector(
        self,
        connector_id: uuid.UUID,
    ) -> ConnectionTestResult:
        connector = self._get(connector_id, manage=True)
        try:
            adapter = _adapter_for(connector)
        except AdapterError as exc:
            return ConnectionTestResult(ok=False, message=str(exc))
        return adapter.test_connection()

    def read_catalog_schemas(
        self,
        connector_id: uuid.UUID,
    ) -> CatalogSchemasPublic:
        schemas = self.adapter_for(connector_id).list_schemas()
        return CatalogSchemasPublic(schemas=schemas)

    def read_catalog_tables(
        self,
        connector_id: uuid.UUID,
        schema: str,
    ) -> CatalogTablesPublic:
        tables = self.adapter_for(connector_id).list_tables(schema)
        return CatalogTablesPublic(schema_name=schema, tables=tables)

    def read_catalog_columns(
        self,
        connector_id: uuid.UUID,
        schema: str,
        table: str,
    ) -> CatalogColumnsPublic:
        columns = self.adapter_for(connector_id).list_columns(schema, table)
        return CatalogColumnsPublic(
            schema_name=schema,
            table_name=table,
            columns=columns,
        )

    def read_table_rows(
        self,
        connector_id: uuid.UUID,
        schema: str,
        table: str,
        limit: int,
        offset: int,
    ) -> TableRowsResult:
        return self.adapter_for(connector_id).fetch_rows(
            schema, table, limit=limit, offset=offset
        )

    def relationships(self, connector_id: uuid.UUID, schema: str) -> Relationships:
        return Relationships(
            schema_name=schema,
            foreign_keys=self.adapter_for(connector_id).foreign_keys(schema),
        )
