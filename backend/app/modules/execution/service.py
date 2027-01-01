import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID, uuid4

from evillab_kit import InvalidInput
from sqlalchemy.exc import SQLAlchemyError

from app.modules.audit.service import AuditService
from app.modules.connectors.adapters import (
    ObjectStorageAdapter,
    rows,
    validate_read_only_sql,
    validate_single_statement,
)
from app.modules.connectors.adapters.base import ReadWindow
from app.modules.connectors.adapters.postgres import PostgresAdapter
from app.modules.connectors.schemas import (
    EditPage,
    ExecuteRequest,
    QueryRequest,
    QueryResult,
    RowBatch,
    StatementResult,
)
from app.modules.connectors.service import ConnectorService
from app.modules.dashboard.service import DashboardService
from app.modules.events.schemas import Partition
from app.modules.execution.comparison import (
    ComparisonRequest,
    ComparisonResult,
    compare_results,
)
from app.modules.execution.joins import (
    JoinRequest,
    check_snapshot,
    join_results,
    validate_join,
)
from app.modules.execution.repository import ActivityRepository
from app.modules.storage.query import query_objects


class TransferInputError(InvalidInput):
    """Static, safe-to-display messages about the selected transfer columns."""


@dataclass
class ExecutionService:
    """Bind execution to the authenticated actor through the connector service."""

    connectors: ConnectorService

    def execute_connector_query(
        self,
        connector_id: UUID,
        query_in: QueryRequest,
        *,
        window: ReadWindow | None = None,
    ) -> QueryResult:
        adapter = self.connectors.query_adapter_for(connector_id)

        def run() -> QueryResult:
            statement = validate_read_only_sql(query_in.sql)
            if isinstance(adapter, ObjectStorageAdapter):
                if window:
                    raise InvalidInput(
                        "Incremental reads require a SQL database source"
                    )
                return query_objects(adapter, statement, query_in.max_rows)
            if window:
                return adapter.execute_query(
                    statement, max_rows=query_in.max_rows, window=window
                )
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

    def _editor(self, cid: UUID) -> PostgresAdapter:
        adapter = self.connectors.adapter_for(cid, write=True)
        if not isinstance(adapter, PostgresAdapter):
            raise InvalidInput("Row editing requires PostgreSQL.")
        return adapter

    def edit_page(self, cid: UUID, schema: str, table: str, offset: int) -> EditPage:
        return rows.preview(self._editor(cid), schema, table, offset)

    def save_rows(
        self, cid: UUID, schema: str, table: str, batch: RowBatch
    ) -> StatementResult:
        adapter = self._editor(cid)
        kinds = [change.kind for change in batch.changes]
        summary = "Edit rows: " + ", ".join(
            f"{kind} {kinds.count(kind)}" for kind in ("insert", "update", "delete")
        )
        return self._track(
            cid, summary, lambda: rows.save(adapter, schema, table, batch), write=True
        )

    def _track[T: (QueryResult, StatementResult)](
        self, cid: UUID, sql: str, run: Callable[[], T], *, write: bool
    ) -> T:
        started = time.monotonic()
        result = None
        actor = self.connectors.principal
        session = self.connectors.repository.session
        audit = AuditService(session)
        event_id = (
            audit.start(actor, cid, write) if write or actor.key_connector_id else None
        )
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
            if event_id is not None:
                audit.finish(event_id, result is not None, rows)
            DashboardService(self.connectors).record(
                cid,
                sql,
                write=write,
                success=result is not None,
                rows=rows,
                duration_ms=round((time.monotonic() - started) * 1000, 2),
            )

    def snapshot(
        self, connector_id: UUID, sql: str, *, window: ReadWindow | None = None
    ) -> QueryResult:
        result = self.execute_connector_query(
            connector_id, QueryRequest(sql=sql, max_rows=2000), window=window
        )
        check_snapshot(result)
        return result

    def compare(self, request: ComparisonRequest) -> ComparisonResult:
        DashboardService(self.connectors).require_session()
        sources = (request.left, request.right)
        for source in sources:
            self.connectors.read_connector(source.connector_id)
            validate_read_only_sql(source.sql)
        left, right = (
            self.execute_connector_query(
                source.connector_id, QueryRequest(sql=source.sql, max_rows=500)
            )
            for source in sources
        )
        return compare_results(left, right, request.keys)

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

    def transfer_events(
        self,
        source: UUID,
        partition: Partition,
        start: str,
        limit: int,
        destination: UUID,
        target: str,
        *,
        before_write: Callable[[], None] | None = None,
    ) -> tuple[int, str]:
        adapter = self.connectors.events_for(source)
        result, cursor = adapter.read_batch(source, partition, start, limit)
        check_snapshot(result)
        if before_write:
            before_write()
        writer = self.connectors.adapter_for(destination, write=True)
        if result.rows:
            writer.append_rows(target, result, upsert_key="event_id")
        return result.row_count, cursor

    def transfer(
        self,
        source: UUID,
        sql: str,
        destination: UUID,
        target: str,
        bucket: str | None,
        *,
        window: ReadWindow | None = None,
        upsert_key: str | None = None,
        before_write: Callable[[], None] | None = None,
    ) -> tuple[int, str | None, str | None]:
        """Recheck destination authorization after reading the source."""
        result = self.snapshot(source, sql, window=window)
        watermark = None
        if window:
            result, watermark = incremental_page(result, window)
        if upsert_key:
            if bucket or upsert_key not in result.columns:
                raise TransferInputError(
                    "Select the upsert key in the source query and use a database target"
                )
            col = result.columns.index(upsert_key)
            if any(row[col] is None for row in result.rows):
                raise TransferInputError("Upsert keys cannot be null")
        if before_write:
            before_write()
        if bucket:
            storage = self.connectors.storage_for(destination, write=True)
            if window and not result.rows:
                return 0, None, watermark
            key = f"{target}/{uuid4()}.jsonl"
            lines = [
                json.dumps(dict(zip(result.columns, row, strict=True)), allow_nan=False)
                for row in result.rows
            ]
            payload = "".join(line + "\n" for line in lines).encode()
            if len(payload) > 8 * 1024**2:
                raise InvalidInput("JSON Lines output exceeds 8 MiB")
            storage.upload(bucket, key, payload)
            return result.row_count, key, watermark
        adapter = self.connectors.adapter_for(destination, write=True)
        if result.rows:
            adapter.append_rows(target, result, upsert_key=upsert_key)
        return result.row_count, target, watermark


def incremental_page(
    data: QueryResult, window: ReadWindow
) -> tuple[QueryResult, str | None]:
    """Validate the full page including the lookahead before moving the cursor."""
    if window.column not in data.columns:
        raise TransferInputError("Select the watermark column in the source query")
    col = data.columns.index(window.column)
    previous = window.after
    for row in data.rows:
        current = row[col]
        if (
            type(current) is not int
            or not -(2**63) <= current < 2**63
            or (previous is not None and current <= previous)
        ):
            raise TransferInputError(
                "Watermarks must be unique, increasing 64-bit integers"
            )
        previous = current
    rows = data.rows[: window.page_size]
    last = rows[-1][col] if rows else window.after
    return data.model_copy(update={"rows": rows, "row_count": len(rows)}), str(
        last
    ) if last is not None else None
