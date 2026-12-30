import time
from collections.abc import Callable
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
from app.modules.dashboard.service import DashboardService
from app.modules.storage.query import query_objects


@dataclass
class ExecutionService:
    """Bind execution to the authenticated actor through the connector service."""

    connectors: ConnectorService

    def execute_connector_query(
        self, connector_id: UUID, query_in: QueryRequest
    ) -> QueryResult:
        adapter = self.connectors.query_adapter_for(connector_id)

        def run() -> QueryResult:
            statement = validate_read_only_sql(query_in.sql)
            if isinstance(adapter, ObjectStorageAdapter):
                return query_objects(adapter, statement, query_in.max_rows)
            return adapter.execute_query(statement, max_rows=query_in.max_rows)

        return self._track(connector_id, query_in.sql, run, write=False)

    def execute_connector_statement(
        self, connector_id: UUID, execute_in: ExecuteRequest
    ) -> StatementResult:
        adapter = self.connectors.adapter_for(connector_id, write=True)

        def run() -> StatementResult:
            statement = validate_single_statement(execute_in.sql)
            return adapter.execute_statement(statement, max_rows=500)

        return self._track(connector_id, execute_in.sql, run, write=True)

    def _track[T: (QueryResult, StatementResult)](
        self, cid: UUID, sql: str, run: Callable[[], T], *, write: bool
    ) -> T:
        started = time.monotonic()
        result = None
        try:
            result = run()
            return result
        finally:
            rows = None
            if result is not None:
                rows = result.row_count
                if (
                    isinstance(result, StatementResult)
                    and result.affected_rows is not None
                ):
                    rows = result.affected_rows
            DashboardService(self.connectors).record(
                cid,
                sql,
                write=write,
                success=result is not None,
                rows=rows,
                duration_ms=round((time.monotonic() - started) * 1000, 2),
            )
