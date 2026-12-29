import uuid
from collections.abc import Callable
from typing import Annotated, Any

from evillab_kit import MessageResponse, Pagination
from fastapi import APIRouter, HTTPException, Query
from sqlmodel import col, func, select

from app.adapters import AdapterError, ConnectionConfig, SourceAdapter, build_adapter
from app.api.deps import CurrentUser, SessionDep
from app.core.crypto import decrypt_secret, encrypt_secret
from app.models import (
    CatalogColumnsPublic,
    CatalogSchemasPublic,
    CatalogTablesPublic,
    ConnectionTestResult,
    Connector,
    ConnectorCreate,
    ConnectorPublic,
    ConnectorsPublic,
    ConnectorTest,
    ConnectorUpdate,
    QueryRequest,
    QueryResult,
    TableRowsResult,
)

router = APIRouter(prefix="/connectors", tags=["connectors"])


def _get_connector(
    session: SessionDep,
    current_user: CurrentUser,
    connector_id: uuid.UUID,
) -> Connector:
    connector = session.get(Connector, connector_id)
    if not connector or connector.is_deleted:
        raise HTTPException(status_code=404, detail="Connector not found")
    if not current_user.is_superuser and connector.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    return connector


def _ensure_unique_name(
    session: SessionDep,
    current_user: CurrentUser,
    name: str,
    *,
    exclude_id: uuid.UUID | None = None,
) -> None:
    statement = select(Connector).where(
        Connector.owner_id == current_user.id,
        col(Connector.is_deleted).is_(False),
        func.lower(Connector.name) == name.lower(),
    )
    if exclude_id is not None:
        statement = statement.where(col(Connector.id) != exclude_id)
    if session.exec(statement).first():
        raise HTTPException(
            status_code=409,
            detail=f"A connector named '{name}' already exists",
        )


def _to_public(connector: Connector) -> ConnectorPublic:
    return ConnectorPublic.model_validate(
        connector,
        update={"has_password": bool(connector.password_encrypted)},
    )


def _password_for_connector(connector: Connector) -> str | None:
    if not connector.password_encrypted:
        return None
    try:
        return decrypt_secret(connector.password_encrypted)
    except ValueError as exc:
        raise AdapterError(str(exc)) from exc


def _config_from_connector(connector: Connector) -> ConnectionConfig:
    return ConnectionConfig(
        host=connector.host,
        port=connector.port,
        database=connector.database,
        username=connector.username,
        password=_password_for_connector(connector),
        sslmode=connector.sslmode,
    )


def _adapter_for(connector: Connector) -> SourceAdapter:
    return build_adapter(connector.driver, _config_from_connector(connector))


def _run_adapter[T](action: Callable[[], T]) -> T:
    try:
        return action()
    except AdapterError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/", response_model=ConnectorsPublic)
def read_connectors(
    session: SessionDep,
    current_user: CurrentUser,
    pagination: Annotated[Pagination, Query()],
) -> ConnectorsPublic:
    filters: list[Any] = [col(Connector.is_deleted).is_(False)]
    if not current_user.is_superuser:
        filters.append(Connector.owner_id == current_user.id)

    count = session.exec(
        select(func.count()).select_from(Connector).where(*filters)
    ).one()
    statement = (
        select(Connector)
        .where(*filters)
        .order_by(col(Connector.created_at).desc())
        .offset(pagination.skip)
        .limit(pagination.limit)
    )
    connectors = session.exec(statement).all()
    return ConnectorsPublic(
        data=[_to_public(connector) for connector in connectors],
        count=count,
    )


@router.post("/", response_model=ConnectorPublic)
def create_connector(
    *,
    session: SessionDep,
    current_user: CurrentUser,
    connector_in: ConnectorCreate,
) -> ConnectorPublic:
    _ensure_unique_name(session, current_user, connector_in.name)
    data = connector_in.model_dump(exclude={"password"})
    connector = Connector(
        **data,
        owner_id=current_user.id,
        password_encrypted=(
            encrypt_secret(connector_in.password) if connector_in.password else None
        ),
    )
    session.add(connector)
    session.commit()
    session.refresh(connector)
    return _to_public(connector)


@router.post("/test", response_model=ConnectionTestResult)
def test_connector_connection(
    *,
    session: SessionDep,
    current_user: CurrentUser,
    test_in: ConnectorTest,
) -> ConnectionTestResult:
    password = test_in.password
    if not password and test_in.connector_id is not None:
        connector = _get_connector(session, current_user, test_in.connector_id)
        try:
            password = _password_for_connector(connector)
        except AdapterError as exc:
            return ConnectionTestResult(ok=False, message=str(exc))
    config = ConnectionConfig(
        host=test_in.host,
        port=test_in.port,
        database=test_in.database,
        username=test_in.username,
        password=password or None,
        sslmode=test_in.sslmode,
    )
    adapter = _run_adapter(lambda: build_adapter(test_in.driver, config))
    return adapter.test_connection()


@router.get("/{connector_id}", response_model=ConnectorPublic)
def read_connector(
    session: SessionDep,
    current_user: CurrentUser,
    connector_id: uuid.UUID,
) -> ConnectorPublic:
    connector = _get_connector(session, current_user, connector_id)
    return _to_public(connector)


@router.put("/{connector_id}", response_model=ConnectorPublic)
def update_connector(
    *,
    session: SessionDep,
    current_user: CurrentUser,
    connector_id: uuid.UUID,
    connector_in: ConnectorUpdate,
) -> ConnectorPublic:
    connector = _get_connector(session, current_user, connector_id)
    update_dict = connector_in.model_dump(
        exclude_unset=True,
        exclude={"password"},
    )
    if "name" in update_dict and update_dict["name"] is not None:
        _ensure_unique_name(
            session,
            current_user,
            update_dict["name"],
            exclude_id=connector.id,
        )
    connector.sqlmodel_update(update_dict)
    if "password" in connector_in.model_fields_set:
        password = connector_in.password
        connector.password_encrypted = encrypt_secret(password) if password else None
    session.add(connector)
    session.commit()
    session.refresh(connector)
    return _to_public(connector)


@router.delete("/{connector_id}", response_model=MessageResponse)
def delete_connector(
    session: SessionDep,
    current_user: CurrentUser,
    connector_id: uuid.UUID,
) -> MessageResponse:
    connector = _get_connector(session, current_user, connector_id)
    connector.soft_delete()
    session.add(connector)
    session.commit()
    return MessageResponse(msg="Connector deleted successfully")


@router.post("/{connector_id}/test", response_model=ConnectionTestResult)
def test_saved_connector(
    session: SessionDep,
    current_user: CurrentUser,
    connector_id: uuid.UUID,
) -> ConnectionTestResult:
    connector = _get_connector(session, current_user, connector_id)
    try:
        adapter = _adapter_for(connector)
    except AdapterError as exc:
        return ConnectionTestResult(ok=False, message=str(exc))
    return adapter.test_connection()


@router.get("/{connector_id}/catalog/schemas", response_model=CatalogSchemasPublic)
def read_catalog_schemas(
    session: SessionDep,
    current_user: CurrentUser,
    connector_id: uuid.UUID,
) -> CatalogSchemasPublic:
    connector = _get_connector(session, current_user, connector_id)
    schemas = _run_adapter(lambda: _adapter_for(connector).list_schemas())
    return CatalogSchemasPublic(schemas=schemas)


@router.get("/{connector_id}/catalog/tables", response_model=CatalogTablesPublic)
def read_catalog_tables(
    session: SessionDep,
    current_user: CurrentUser,
    connector_id: uuid.UUID,
    schema: str = Query(default="public", min_length=1, max_length=128),
) -> CatalogTablesPublic:
    connector = _get_connector(session, current_user, connector_id)
    tables = _run_adapter(lambda: _adapter_for(connector).list_tables(schema))
    return CatalogTablesPublic(schema_name=schema, tables=tables)


@router.get(
    "/{connector_id}/catalog/tables/{schema}/{table}/columns",
    response_model=CatalogColumnsPublic,
)
def read_catalog_columns(
    session: SessionDep,
    current_user: CurrentUser,
    connector_id: uuid.UUID,
    schema: str,
    table: str,
) -> CatalogColumnsPublic:
    connector = _get_connector(session, current_user, connector_id)
    columns = _run_adapter(lambda: _adapter_for(connector).list_columns(schema, table))
    return CatalogColumnsPublic(
        schema_name=schema,
        table_name=table,
        columns=columns,
    )


@router.get(
    "/{connector_id}/catalog/tables/{schema}/{table}/rows",
    response_model=TableRowsResult,
)
def read_table_rows(
    session: SessionDep,
    current_user: CurrentUser,
    connector_id: uuid.UUID,
    schema: str,
    table: str,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TableRowsResult:
    connector = _get_connector(session, current_user, connector_id)
    return _run_adapter(
        lambda: _adapter_for(connector).fetch_rows(
            schema,
            table,
            limit=limit,
            offset=offset,
        )
    )


@router.post("/{connector_id}/query", response_model=QueryResult)
def execute_connector_query(
    *,
    session: SessionDep,
    current_user: CurrentUser,
    connector_id: uuid.UUID,
    query_in: QueryRequest,
) -> QueryResult:
    connector = _get_connector(session, current_user, connector_id)
    return _run_adapter(
        lambda: _adapter_for(connector).execute_query(
            query_in.sql,
            max_rows=query_in.max_rows,
        )
    )
