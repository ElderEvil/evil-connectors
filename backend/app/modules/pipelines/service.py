import re
from datetime import UTC, datetime, timedelta
from time import monotonic
from uuid import UUID

from evillab_kit import AccessDenied, InvalidInput, NotFound
from sqlmodel import Session

from app.core.crypto import decrypt_secret, encrypt_secret
from app.modules.connectors.adapters import DRIVERS
from app.modules.connectors.adapters.base import ReadWindow
from app.modules.connectors.adapters.sql import insert_target, validate_read_only_sql
from app.modules.connectors.repository import ConnectorRepository
from app.modules.connectors.service import ConnectorService
from app.modules.execution.service import ExecutionService, TransferInputError
from app.modules.pipelines.models import Pipeline, PipelineRun
from app.modules.pipelines.repository import PipelineRepository
from app.modules.pipelines.schemas import PipelineCreate, PipelineOverview
from app.shared.principal import Principal


class PipelineService:
    def __init__(self, connectors: ConnectorService):
        if connectors.principal.key_connector_id is not None:
            raise AccessDenied("Sign in to use pipelines")
        self.connectors = connectors
        self.uid = connectors.principal.user_id
        self.repo = PipelineRepository(connectors.repository.session)

    def all(self):
        return self.repo.list_for(self.uid)

    def review(self, pid: UUID) -> str:
        item = self.repo.lock(self.uid, pid)
        if not item:
            raise NotFound("Pipeline not found")
        self.connectors.read_connector(item.source_id)
        return decrypt_secret(item.sql_encrypted)

    def _check(self, item: Pipeline) -> None:
        source = DRIVERS[self.connectors.read_connector(item.source_id).driver]
        if not source.query:
            raise InvalidInput(f"{source.label} does not support pipeline queries")
        if item.watermark_column and not source.catalog:
            raise InvalidInput("Incremental reads require a SQL database source")
        if item.upsert_key:
            dest = DRIVERS[self.connectors.read_connector(item.destination_id).driver]
            if item.bucket or not dest.upsert:
                raise InvalidInput("This destination does not support targeted upserts")
        if item.bucket:
            self.connectors.storage_for(item.destination_id, write=True)
        else:
            self.connectors.adapter_for(item.destination_id, write=True)

    def _save(self, item: Pipeline) -> Pipeline:
        self.repo.save(item)
        self.repo.session.commit()
        return item

    def create(self, body: PipelineCreate, pid: UUID | None = None) -> Pipeline:
        previous = self._locked(pid) if pid else None
        sql = validate_read_only_sql(body.sql)
        if body.bucket:
            if not re.fullmatch(r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*", body.target):
                raise InvalidInput(
                    "Use letters, digits, underscores, dashes and slash-separated folders"
                )
        else:
            insert_target(body.target, ["id"])
        item = Pipeline(
            **body.model_dump(exclude={"sql", "name"}),
            name=body.name.strip(),
            user_id=self.uid,
            sql_encrypted=encrypt_secret(sql),
        )
        self._check(item)
        if previous:
            if previous.watermark is not None and (
                decrypt_secret(previous.sql_encrypted) != sql
                or any(
                    getattr(item, key) != getattr(previous, key)
                    for key in (
                        "source_id",
                        "destination_id",
                        "bucket",
                        "target",
                        "watermark_column",
                        "upsert_key",
                    )
                )
            ):
                previous.watermark = None
            previous.sqlmodel_update(
                item.model_dump(
                    include={
                        "watermark_column",
                        "upsert_key",
                        "source_id",
                        "destination_id",
                        "name",
                        "sql_encrypted",
                        "target",
                        "bucket",
                        "interval_minutes",
                    }
                )
            )
            previous.next_run = None
            previous.status = "ready"
            previous.last_run = None
            previous.last_rows = None
            previous.last_output = None
            previous.last_error = None
            return self._save(previous)
        return self._save(item)

    def history(self, pid: UUID):
        return self.repo.history(self.uid, pid)

    def overview(self) -> PipelineOverview:
        beat = self.repo.heartbeat()
        jobs = self.all()
        return PipelineOverview(
            online=bool(
                beat and datetime.now(UTC) - beat.seen_at < timedelta(seconds=60)
            ),
            heartbeat=beat.seen_at if beat else None,
            running=sum(j.status == "running" for j in jobs),
            failed=sum(j.status == "failed" for j in jobs),
            scheduled=sum(j.next_run is not None for j in jobs),
        )

    def _locked(self, pid: UUID, *, remove: bool = False) -> Pipeline:
        item = self.repo.lock(self.uid, pid)
        if not item:
            raise NotFound("Pipeline not found")
        if item.status == "running" and not (
            remove
            and item.last_run
            and item.last_run < datetime.now(UTC) - timedelta(hours=1)
        ):
            raise InvalidInput("Pipeline already running")
        return item

    def schedule(self, pid: UUID, enabled: bool) -> Pipeline:
        item = self._locked(pid)
        item.next_run = None
        if enabled:
            if not item.interval_minutes:
                raise InvalidInput("Manual pipelines have no schedule")
            self._check(item)
            item.next_run = datetime.now(UTC) + timedelta(minutes=item.interval_minutes)
        return self._save(item)

    def reset_watermark(self, pid: UUID) -> Pipeline:
        item = self._locked(pid)
        self._check(item)
        if not item.watermark_column:
            raise InvalidInput("Only incremental pipelines have a watermark")
        item.watermark = None
        item.next_run = None
        return self._save(item)

    def remove(self, pid: UUID) -> None:
        self.repo.delete(self._locked(pid, remove=True))
        self.repo.session.commit()

    def run(self, pid: UUID) -> Pipeline:
        item = self._locked(pid)
        return self._execute(item, "retry" if item.status == "failed" else "manual")

    def _execute(self, item: Pipeline, trigger: str = "scheduled") -> Pipeline:
        # Reserve the job before execution. Query history commits independently.
        scheduled = item.next_run is not None
        item.last_run = datetime.now(UTC)
        item.next_run = None
        item.last_error = None
        item.last_output = None
        item.last_rows = None
        item.status = "running"
        started = monotonic()
        run = PipelineRun(
            pipeline_id=item.id, started_at=item.last_run, trigger=trigger
        )
        self.repo.record(run)
        self._save(item)

        def phase(label: str) -> None:
            run.phase = label
            self.repo.session.commit()

        try:
            self._check(item)
            phase("reading source")
            window = (
                ReadWindow(
                    item.watermark_column,
                    int(item.watermark) if item.watermark is not None else None,
                )
                if item.watermark_column
                else None
            )
            rows, output, watermark = ExecutionService(self.connectors).transfer(
                item.source_id,
                decrypt_secret(item.sql_encrypted),
                item.destination_id,
                item.target,
                item.bucket,
                window=window,
                upsert_key=item.upsert_key,
                before_write=lambda: phase("writing destination"),
            )
        except Exception as exc:
            self.repo.session.rollback()
            item.status = "failed"
            item.last_error = (
                str(exc)
                if isinstance(exc, TransferInputError)
                else f"Transfer failed while {run.phase}. Inspect the destination before retrying."
            )
        else:
            item.status = "succeeded"
            item.watermark = watermark
            item.last_rows = rows
            item.last_output = output
            if scheduled and item.interval_minutes:
                item.next_run = datetime.now(UTC) + timedelta(
                    minutes=item.interval_minutes
                )
        run.duration_ms = round((monotonic() - started) * 1000)
        run.watermark = item.watermark
        run.rows = item.last_rows
        run.output = item.last_output
        run.error = item.last_error
        run.status = item.status
        if run.status == "succeeded":
            run.phase = "completed"
        return self._save(item)


def heartbeat(session: Session) -> None:
    PipelineRepository(session).beat(datetime.now(UTC))
    session.commit()


def run_due(session: Session) -> bool:
    repo = PipelineRepository(session)
    item = repo.due(datetime.now(UTC))
    if item is None:
        return False
    owner = repo.owner(item.user_id)
    if not owner or not owner.is_active:
        item.next_run = None
        item.status = "failed"
        item.last_error = "Account unavailable"
        item.last_run = datetime.now(UTC)
        item.last_output = item.last_rows = None
        repo.record(
            PipelineRun(
                pipeline_id=item.id,
                started_at=item.last_run,
                trigger="scheduled",
                status="failed",
                duration_ms=0,
                error=item.last_error,
            )
        )
        session.commit()
        return True
    actor = Principal(user_id=owner.id, is_superuser=owner.is_superuser)
    PipelineService(ConnectorService(ConnectorRepository(session), actor))._execute(
        item
    )
    return True
