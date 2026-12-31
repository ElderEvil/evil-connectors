import uuid
from dataclasses import dataclass

from evillab_kit import MessageResponse, Pagination

from app.core.config import settings
from app.core.crypto import encrypt_secret
from app.modules.connectors.adapters import (
    DRIVERS,
    AdapterError,
    DocumentAdapter,
    KeyValueAdapter,
    ObjectStorageAdapter,
    SourceAdapter,
    SQLAdapter,
    build_adapter,
)
from app.modules.connectors.adapters.kafka import KafkaAdapter
from app.modules.connectors.adapters.kubernetes import KubernetesAdapter
from app.modules.connectors.adapters.linux_health import LinuxHealthAdapter
from app.modules.connectors.configuration import (
    prepare_connection,
    resolve_config,
    saved_config,
    saved_password,
)
from app.modules.connectors.errors import (
    AccessDenied,
    ConnectorNotFound,
    DuplicateName,
    InvalidConnection,
)
from app.modules.connectors.health_schemas import LinuxHealth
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


def _adapter_for(connector: Connector) -> SourceAdapter:
    if (
        connector.driver == ConnectorDriver.KUBERNETES
        and connector.id == settings.PROWLER_CONNECTION_ID
    ):
        if (
            not settings.PROWLER_CONFIGMAP_URL
            or connector.endpoint != settings.PROWLER_CONFIGMAP_URL
        ):
            raise InvalidConnection("The configured report source has changed.")
        return KubernetesAdapter(saved_config(connector), projected=True)
    return build_adapter(
        ConnectorDriver(connector.driver),
        saved_config(connector),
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
                "assistant_enabled": DRIVERS[connector.driver].catalog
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
            self.repository.session,
            self._get(connector_id, manage=True),
            self.principal,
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
        if DRIVERS[connector.driver].form == "storage":
            raise InvalidConnection(
                "Object storage supports read-only queries without a database catalog"
            )
        adapter = _adapter_for(connector)
        if not isinstance(adapter, SQLAdapter):
            raise InvalidConnection("This connector does not support SQL")
        return adapter

    def _read_key_adapter(self, connector_id: uuid.UUID) -> SourceAdapter:
        if (
            not self.principal.key_id
            or self.principal.key_can_write
            or self.principal.key_connector_id != connector_id
        ):
            raise AccessDenied("Use a read-only API key scoped to this connection.")
        return _adapter_for(self._get(connector_id))

    def linux_health(self, connector_id: uuid.UUID) -> LinuxHealth:
        adapter = self._read_key_adapter(connector_id)
        if not isinstance(adapter, LinuxHealthAdapter):
            raise InvalidConnection("Choose a Linux health connection.")
        return LinuxHealth(connection_id=connector_id, **adapter.read().model_dump())

    def prowler_report(self, connector_id: uuid.UUID) -> str:
        adapter = self._read_key_adapter(connector_id)
        if not isinstance(adapter, KubernetesAdapter):
            raise InvalidConnection("Choose a Kubernetes report connection.")
        return adapter.report()

    def events_for(self, connector_id: uuid.UUID) -> KafkaAdapter:
        adapter = _adapter_for(self._get(connector_id))
        if not isinstance(adapter, KafkaAdapter):
            raise InvalidConnection("This connector does not support Kafka events")
        return adapter

    def documents_for(self, connector_id: uuid.UUID) -> DocumentAdapter:
        connector = self._get(connector_id)
        if DRIVERS[connector.driver].form != "mongodb":
            raise InvalidConnection("This connector does not support documents")
        adapter = _adapter_for(connector)
        if not isinstance(adapter, DocumentAdapter):
            raise InvalidConnection("This connector does not support documents")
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
        if DRIVERS[connector.driver].form != "storage":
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
        driver, normalized = prepare_connection(connector_in)
        connector = Connector(
            name=connector_in.name,
            driver=driver,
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
        existing = (
            self._get(test_in.connector_id, manage=True)
            if test_in.connector_id
            else None
        )
        driver, fields = prepare_connection(test_in, existing)
        try:
            password = test_in.password or (
                saved_password(existing) if existing else None
            )
        except AdapterError as exc:
            return ConnectionTestResult(ok=False, message=str(exc))
        owner = existing.owner_id if existing else self.principal.user_id
        return build_adapter(
            driver, resolve_config(owner, fields, password)
        ).test_connection()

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
        if connector.id == settings.PROWLER_CONNECTION_ID:
            raise AccessDenied("This report source is managed by the operator.")
        name = connector_in.name
        if name is not None and self.repository.name_exists(
            connector.owner_id, name, connector.id
        ):
            raise DuplicateName(f"A connector named '{name}' already exists")
        driver, normalized = prepare_connection(connector_in, connector)
        if name is not None:
            connector.name = name
        connector.driver = driver
        for key, value in normalized.items():
            setattr(connector, key, value)
        if "password" in connector_in.model_fields_set:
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
