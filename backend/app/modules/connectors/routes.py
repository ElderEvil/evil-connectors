import uuid
from typing import Annotated

from evillab_kit import MessageResponse, Pagination
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import PlainTextResponse

from app.api.deps import SessionDep, TokenDep, get_current_user
from app.modules.connectors.adapters.base import AdapterError
from app.modules.connectors.adapters.kubernetes import InvalidReport, ReportTooLarge
from app.modules.connectors.adapters.linux_health import InvalidSnapshot
from app.modules.connectors.assistant import (
    SchemaAnswer,
    SchemaQuestion,
    prepare_prompt,
)
from app.modules.connectors.health_schemas import LinuxHealth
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
    ExecuteRequest,
    QueryRequest,
    QueryResult,
    Relationships,
    StatementResult,
    TableRowsResult,
)
from app.modules.connectors.service import ConnectorService
from app.modules.execution.service import ExecutionService
from app.modules.permissions.service import authenticate_key
from app.shared.principal import Principal

router = APIRouter(prefix="/connectors", tags=["connectors"])


def get_connector_service(session: SessionDep, token: TokenDep) -> ConnectorService:
    if token.startswith("ec_"):
        actor = authenticate_key(session, token)
        if actor is None:
            raise HTTPException(status_code=401, detail="Invalid or expired API key")
        return ConnectorService(ConnectorRepository(session), actor)
    current_user = get_current_user(session, token)
    principal = Principal(
        user_id=current_user.id, is_superuser=current_user.is_superuser
    )
    return ConnectorService(ConnectorRepository(session), principal)


Connectors = Annotated[ConnectorService, Depends(get_connector_service)]


def get_execution_service(connectors: Connectors) -> ExecutionService:
    return ExecutionService(connectors)


Execution = Annotated[ExecutionService, Depends(get_execution_service)]


@router.get("/", response_model=ConnectorsPublic)
def read_connectors(
    connectors: Connectors,
    pagination: Annotated[Pagination, Query()],
) -> ConnectorsPublic:
    return connectors.read_connectors(pagination=pagination)


@router.post("/", response_model=ConnectorPublic)
def create_connector(
    *,
    connectors: Connectors,
    connector_in: ConnectorCreate,
) -> ConnectorPublic:
    return connectors.create_connector(connector_in=connector_in)


@router.post("/test", response_model=ConnectionTestResult)
def test_connector_connection(
    *,
    connectors: Connectors,
    test_in: ConnectorTest,
) -> ConnectionTestResult:
    return connectors.test_connector_connection(test_in=test_in)


@router.get("/{connector_id}", response_model=ConnectorPublic)
def read_connector(
    connectors: Connectors,
    connector_id: uuid.UUID,
) -> ConnectorPublic:
    return connectors.read_connector(connector_id=connector_id)


@router.put("/{connector_id}", response_model=ConnectorPublic)
def update_connector(
    *,
    connectors: Connectors,
    connector_id: uuid.UUID,
    connector_in: ConnectorUpdate,
) -> ConnectorPublic:
    return connectors.update_connector(
        connector_id=connector_id, connector_in=connector_in
    )


@router.delete("/{connector_id}", response_model=MessageResponse)
def delete_connector(
    connectors: Connectors,
    connector_id: uuid.UUID,
) -> MessageResponse:
    return connectors.delete_connector(connector_id=connector_id)


@router.post("/{connector_id}/test", response_model=ConnectionTestResult)
def test_saved_connector(
    connectors: Connectors,
    connector_id: uuid.UUID,
) -> ConnectionTestResult:
    return connectors.test_saved_connector(connector_id=connector_id)


@router.get("/{connector_id}/catalog/schemas", response_model=CatalogSchemasPublic)
def read_catalog_schemas(
    connectors: Connectors,
    connector_id: uuid.UUID,
) -> CatalogSchemasPublic:
    return connectors.read_catalog_schemas(connector_id=connector_id)


@router.get("/{connector_id}/catalog/tables", response_model=CatalogTablesPublic)
def read_catalog_tables(
    connectors: Connectors,
    connector_id: uuid.UUID,
    schema: str = Query(default="public", min_length=1, max_length=128),
) -> CatalogTablesPublic:
    return connectors.read_catalog_tables(connector_id=connector_id, schema=schema)


@router.get(
    "/{connector_id}/catalog/tables/{schema}/{table}/columns",
    response_model=CatalogColumnsPublic,
)
def read_catalog_columns(
    connectors: Connectors,
    connector_id: uuid.UUID,
    schema: str,
    table: str,
) -> CatalogColumnsPublic:
    return connectors.read_catalog_columns(
        connector_id=connector_id, schema=schema, table=table
    )


@router.get(
    "/{connector_id}/catalog/tables/{schema}/{table}/rows",
    response_model=TableRowsResult,
)
def read_table_rows(
    connectors: Connectors,
    connector_id: uuid.UUID,
    schema: str,
    table: str,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TableRowsResult:
    return connectors.read_table_rows(
        connector_id=connector_id,
        schema=schema,
        table=table,
        limit=limit,
        offset=offset,
    )


@router.post("/{connector_id}/query", response_model=QueryResult)
def execute_connector_query(
    *,
    execution: Execution,
    connector_id: uuid.UUID,
    query_in: QueryRequest,
) -> QueryResult:
    return execution.execute_connector_query(
        connector_id=connector_id, query_in=query_in
    )


@router.post("/{connector_id}/execute", response_model=StatementResult)
def execute_connector_statement(
    *,
    execution: Execution,
    connector_id: uuid.UUID,
    execute_in: ExecuteRequest,
) -> StatementResult:
    return execution.execute_connector_statement(
        connector_id=connector_id, execute_in=execute_in
    )


@router.post("/{connector_id}/assistant")
def ask_connector_schema(
    connector_id: uuid.UUID, request: SchemaQuestion, connectors: Connectors
) -> SchemaAnswer:
    """Explain one table or suggest a draft. Never execute generated SQL."""
    prompt = prepare_prompt(connectors, connector_id, request)
    from app.ai.schema import AssistantUnavailable, ask_schema

    try:
        return ask_schema(prompt)
    except AssistantUnavailable as exc:
        raise HTTPException(503, "The schema assistant is unavailable") from exc


@router.get("/{connector_id}/catalog/relationships")
def read_relationships(
    connectors: Connectors,
    connector_id: uuid.UUID,
    schema: str = Query(min_length=1, max_length=128),
) -> Relationships:
    return connectors.relationships(connector_id, schema)


class ProwlerCSV(PlainTextResponse):
    media_type = "text/csv"


@router.get(
    "/{connection_id}/prowler",
    response_class=ProwlerCSV,
    responses={
        403: {"description": "A scoped read-only key is required"},
        413: {"description": "Report too large"},
        502: {"description": "Invalid ConfigMap or report"},
        503: {"description": "Source unavailable"},
    },
)
def read_prowler_report(connection_id: uuid.UUID, connectors: Connectors) -> ProwlerCSV:
    headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
    try:
        report = connectors.prowler_report(connection_id)
    except ReportTooLarge as exc:
        raise HTTPException(413, str(exc), headers=headers) from None
    except InvalidReport as exc:
        raise HTTPException(502, str(exc), headers=headers) from None
    except AdapterError:
        raise HTTPException(
            503, "Kubernetes report unavailable.", headers=headers
        ) from None
    return ProwlerCSV(report, headers=headers)


@router.get(
    "/{connection_id}/linux-health",
    responses={
        403: {"description": "A scoped read-only key is required"},
        502: {"description": "Malformed Linux health snapshot"},
        503: {"description": "No current source data"},
    },
)
def read_linux_health(
    connection_id: uuid.UUID, connectors: Connectors, response: Response
) -> LinuxHealth:
    headers = {"Cache-Control": "no-store"}
    response.headers.update(headers)
    try:
        return connectors.linux_health(connection_id)
    except InvalidSnapshot as exc:
        raise HTTPException(502, str(exc), headers=headers) from None
    except AdapterError:
        raise HTTPException(
            503, "Current Linux health data unavailable.", headers=headers
        ) from None
