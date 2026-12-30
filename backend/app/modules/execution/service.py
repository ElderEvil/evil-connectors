from dataclasses import dataclass
from uuid import UUID

from app.modules.connectors.adapters import (
    ObjectStorageAdapter,
    validate_read_only_sql,
    validate_single_statement,
)
from app.modules.connectors.schemas import (
    ExecuteRequest,
    QueryRequest,
    QueryResult,
    StatementResult,
)
from app.modules.connectors.service import ConnectorService
from app.modules.storage.query import query_objects


@dataclass
class ExecutionService:
    """Bind execution to the authenticated actor through the connector service."""

    connectors: ConnectorService

    def execute_connector_query(
        self, connector_id: UUID, query_in: QueryRequest
    ) -> QueryResult:
        adapter = self.connectors.query_adapter_for(connector_id)
        statement = validate_read_only_sql(query_in.sql)
        if isinstance(adapter, ObjectStorageAdapter):
            return query_objects(adapter, statement, query_in.max_rows)
        return adapter.execute_query(statement, max_rows=query_in.max_rows)

    def execute_connector_statement(
        self, connector_id: UUID, execute_in: ExecuteRequest
    ) -> StatementResult:
        adapter = self.connectors.adapter_for(connector_id, write=True)
        statement = validate_single_statement(execute_in.sql)
        return adapter.execute_statement(statement, max_rows=500)
