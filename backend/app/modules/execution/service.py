import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID, uuid4

from evillab_kit import InvalidInput
from sqlalchemy.exc import SQLAlchemyError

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
from app.modules.execution.joins import (
    JoinRequest,
    check_snapshot,
    join_results,
    validate_join,
)
from app.modules.execution.repository import ActivityRepository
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
        actor = self.connectors.principal
        session = self.connectors.repository.session
        activity = ActivityRepository(session, actor.user_id)
        qid = None
        if actor.key_connector_id is None:
            try:
                qid = activity.start(cid, write)
                session.commit()
            except SQLAlchemyError:
                session.rollback()
        try:
            result = run()
            return result
        finally:
            if qid:
                try:
                    activity.finish(qid)
                    session.commit()
                except SQLAlchemyError:
                    session.rollback()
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

    def snapshot(self, connector_id: UUID, sql: str) -> QueryResult:
        result = self.execute_connector_query(
            connector_id, QueryRequest(sql=sql, max_rows=2000)
        )
        check_snapshot(result)
        return result

    def join(self, request: JoinRequest) -> QueryResult:
        DashboardService(self.connectors).require_session()
        sql = validate_join(request)
        started = time.monotonic()
        for source in request.sources:
            self.connectors.read_connector(source.connector_id)
            validate_read_only_sql(source.sql)
        sources = {
            source.alias: self.snapshot(source.connector_id, source.sql)
            for source in request.sources
        }
        return join_results(sql, sources, request.max_rows, started)

    def transfer(
        self,
        source: UUID,
        sql: str,
        destination: UUID,
        target: str,
        bucket: str | None,
        *,
        before_write: Callable[[], None] | None = None,
    ) -> tuple[int, str | None]:
        """Recheck destination authorization after reading the source."""
        result = self.snapshot(source, sql)
        if before_write:
            before_write()
        if bucket:
            storage = self.connectors.storage_for(destination, write=True)
            key = f"{target}/{uuid4()}.jsonl"
            lines = [
                json.dumps(dict(zip(result.columns, row, strict=True)), allow_nan=False)
                for row in result.rows
            ]
            payload = "".join(line + "\n" for line in lines).encode()
            if len(payload) > 8 * 1024**2:
                raise InvalidInput("JSON Lines output exceeds 8 MiB")
            storage.upload(bucket, key, payload)
            return result.row_count, key
        adapter = self.connectors.adapter_for(destination, write=True)
        if result.rows:
            adapter.append_rows(target, result)
        return result.row_count, target
