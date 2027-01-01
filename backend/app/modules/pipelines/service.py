import re
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from time import monotonic
from uuid import UUID

from evillab_kit import AccessDenied, Conflict, InvalidInput, NotFound, utcnow
from sqlmodel import Session

from app.core.config import settings
from app.core.crypto import decrypt_secret, encrypt_secret
from app.modules.connectors.adapters import DRIVERS
from app.modules.connectors.adapters.base import ReadWindow
from app.modules.connectors.adapters.kafka import InvalidRecord, OffsetExpired
from app.modules.connectors.adapters.sql import insert_target, validate_read_only_sql
from app.modules.connectors.repository import ConnectorRepository
from app.modules.connectors.service import ConnectorService
from app.modules.execution.service import ExecutionService, TransferInputError
from app.modules.pipelines import diagnostics, jev, kuma
from app.modules.pipelines.models import Pipeline, PipelineRun
from app.modules.pipelines.repository import PipelineRepository
from app.modules.pipelines.schemas import (
    DestinationCheck,
    FailureAssessment,
    FailureEvidence,
    FailurePhase,
    KumaTest,
    MetricWindow,
    PartitionLag,
    PipelineCreate,
    PipelineMetrics,
    PipelineOverview,
    RunBucket,
    StreamSource,
)
from app.shared.principal import Principal

# Well beyond a normal transfer. A shorter limit risks retrying a live append.
RESERVATION = timedelta(hours=1)


def _interrupt(repo: PipelineRepository, item: Pipeline) -> None:
    """Fail an abandoned run without replaying it. The write may have landed."""
    item.status = "failed"
    item.last_error = (
        "The run was interrupted. Inspect the destination before retrying."
    )
    run = repo.latest_run(item)
    if run:
        run.status = "failed"
        run.error = item.last_error


def recover_interrupted(session: Session) -> None:
    repo = PipelineRepository(session)
    items = repo.abandoned(utcnow() - RESERVATION)
    for item in items:
        _interrupt(repo, item)
    kuma.commit_results(session, items)


class PipelineService:
    def __init__(self, connectors: ConnectorService):
        if connectors.principal.key_connector_id is not None:
            raise AccessDenied("Sign in to use pipelines")
        # Batches and edits lock pipeline rows across connector calls.
        self.connectors = replace(connectors, keep_transaction=True)
        self.uid = connectors.principal.user_id
        self.repo = PipelineRepository(connectors.repository.session)

    def all(self):
        # Manual transfers also need recovery when no worker is online.
        recover_interrupted(self.repo.session)
        return self.repo.list_for(self.uid)

    def review(self, pid: UUID) -> str:
        item = self.repo.lock(self.uid, pid)
        if not item:
            raise NotFound("Pipeline not found")
        self.connectors.read_connector(item.source_id)
        if item.stream:
            raise InvalidInput("Kafka pipelines have no SQL")
        return decrypt_secret(item.sql_encrypted)

    def _check(self, item: Pipeline) -> None:
        source = DRIVERS[self.connectors.read_connector(item.source_id).driver]
        if item.stream:
            if source.form != "kafka":
                raise InvalidInput("Select a Kafka source")
            dest = DRIVERS[self.connectors.read_connector(item.destination_id).driver]
            if not dest.upsert:
                raise InvalidInput("Kafka requires a destination that supports upserts")
            self.connectors.adapter_for(item.destination_id, write=True)
            return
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
        if body.stream:
            if any(
                (
                    body.sql,
                    body.bucket,
                    body.upsert_key,
                    body.watermark_column,
                    body.interval_minutes,
                )
            ):
                raise InvalidInput(
                    "Kafka pipelines use partition offsets and automatic event IDs"
                )
            sql = ""
        elif body.sql:
            sql = validate_read_only_sql(body.sql)
        else:
            raise InvalidInput("Enter a read-only source query")
        if body.bucket:
            if not re.fullmatch(r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*", body.target):
                raise InvalidInput(
                    "Use letters, digits, underscores, dashes and slash-separated folders"
                )
        else:
            insert_target(body.target, ["id"])
        item = Pipeline(
            **body.model_dump(exclude={"sql", "name", "kuma_url"}),
            name=body.name.strip(),
            user_id=self.uid,
            sql_encrypted=encrypt_secret(sql),
        )
        self._check(item)
        if "kuma_url" in body.model_fields_set:
            target = previous or item
            target.kuma_token_encrypted = (
                kuma.encrypted_token(body.kuma_url)
                if body.kuma_url is not None
                else None
            )
            target.kuma_attempt = target.kuma_delivery_failed = None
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
            if (
                item.source_id != previous.source_id
                or item.destination_id != previous.destination_id
                or item.target != previous.target
                or any(
                    (item.stream or {}).get(field) != (previous.stream or {}).get(field)
                    for field in ("topic", "partition", "start")
                )
            ):
                previous.next_offset = None
            previous.retry_count = 0
            previous.sqlmodel_update(
                item.model_dump(
                    include={
                        "stream",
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

    def test_kuma(self, body: KumaTest) -> bool:
        item = self._owned(body.pipeline_id) if body.pipeline_id else None
        secret = item.kuma_token_encrypted if item else None
        if body.kuma_url is not None:
            secret = kuma.encrypted_token(body.kuma_url)
        if not secret or not settings.UPTIME_KUMA_URL:
            raise InvalidInput("Provide a Kuma Push link")
        name = (body.name or "").strip() or (item.name if item else "Pipeline")
        self.repo.session.close()
        return kuma.send(secret, name, "Test")

    def history(self, pid: UUID):
        return self.repo.history(self.uid, pid)

    def _owned(self, pid: UUID) -> Pipeline:
        item = self.repo.find(self.uid, pid)
        if item is None:
            raise NotFound("Pipeline not found")
        return item

    def diagnose(self, pid: UUID, run_id: UUID) -> DestinationCheck:
        item = self._owned(pid)
        run = self.repo.find_run(pid, run_id)
        if run is None:
            raise NotFound("Run not found")
        if not diagnostics.eligible(item, run):
            raise Conflict("Check the latest failed database write only")
        source = self.connectors.read_connector(item.source_id)
        destination = self.connectors.read_connector(item.destination_id)
        adapter = self.connectors.adapter_for(item.destination_id, write=True)
        return diagnostics.inspect_destination(item, source, destination, adapter)

    def triage(self, pid: UUID, run_id: UUID) -> FailureAssessment:
        item = self._owned(pid)
        self.connectors.read_connector(item.source_id)
        self.connectors.read_connector(item.destination_id)
        run = self.repo.find_run(pid, run_id)
        if run is None:
            raise NotFound("Run not found")
        if run.status != "failed":
            raise InvalidInput("Only failed runs can be assessed")
        if run.assessment:
            return FailureAssessment.model_validate(run.assessment)
        if not jev.enabled():
            raise jev.JevUnavailable
        visible = matched = None
        if diagnostics.eligible(item, run):
            check = self.diagnose(pid, run_id)
            if check.status in ("missing", "missing_columns"):
                raise Conflict(
                    "Recheck the destination and resolve missing tables or columns first"
                )
            if check.status != "unavailable":
                visible = check.status != "not_visible"
            if check.status == "matched":
                matched = True
        # Refresh after catalog I/O so concurrent requests share one reservation.
        run = self.repo.lock_run(pid, run_id)
        if run is None:
            raise NotFound("Run not found")
        if run.assessment:
            return FailureAssessment.model_validate(run.assessment)
        now = utcnow()
        if run.triage_requested_at and now - run.triage_requested_at < timedelta(
            minutes=1
        ):
            raise Conflict("Please wait one minute between assessments")
        previous = self.repo.previous_attempts(run)
        failed = [phase for status, phase in previous if status == "failed"]
        ms = run.duration_ms
        phases: dict[str, FailurePhase] = {
            "checking access": "access",
            "reading source": "source",
            "writing destination": "destination",
        }
        evidence = FailureEvidence(
            destination_visible=visible,
            column_names_match=matched,
            phase=phases.get(run.phase, "unknown"),
            trigger=run.trigger
            if run.trigger in ("scheduled", "manual", "retry")
            else "unknown",
            duration="unknown"
            if ms is None
            else "under_1s"
            if ms < 1000
            else "1_to_15s"
            if ms <= 15000
            else "over_15s",
            earlier_attempts=len(previous),
            earlier_failures=len(failed),
            same_phase_failures=failed.count(run.phase),
        )
        # Reserve before egress. Do not hold a DB lock while waiting on Jev.
        run.triage_requested_at = now
        self.repo.session.commit()
        assessment = jev.assess(evidence)
        current = self.repo.lock_run(pid, run_id)
        if current is None:
            raise NotFound("Run no longer exists")
        if current.triage_requested_at != now:
            raise Conflict("A newer assessment was requested")
        current.assessment = assessment.model_dump(mode="json")
        self.repo.session.commit()
        return assessment

    def metrics(self, window: MetricWindow, pid: UUID | None) -> PipelineMetrics:
        if pid is not None:
            self._owned(pid)
        minutes, count = {"1h": (1, 60), "24h": (60, 24), "7d": (360, 28)}[window]
        step = timedelta(minutes=minutes)
        end = utcnow()
        start = end - step * count
        buckets = [RunBucket(started_at=start + i * step) for i in range(count)]
        for at, ok, failed, rows, duration, timed in self.repo.metrics(
            self.uid, pid, start, end, step
        ):
            buckets[(at - start) // step] = RunBucket(
                started_at=at,
                succeeded=ok,
                failed=failed,
                rows=rows,
                duration_ms=duration,
                timed_runs=timed,
            )
        return PipelineMetrics(interval_minutes=minutes, buckets=buckets)

    def lag(self, pid: UUID) -> PartitionLag:
        item = self._owned(pid)
        if not item.stream:
            raise InvalidInput("Only Kafka pipelines have partition lag")
        adapter = self.connectors.events_for(item.source_id)
        low, high = adapter.bounds(StreamSource.model_validate(item.stream))
        cursor = int(item.next_offset) if item.next_offset is not None else None
        available = cursor is not None and low <= cursor <= high
        return PartitionLag(
            observed_at=utcnow(),
            earliest=str(low),
            end=str(high),
            next_offset=item.next_offset,
            lag=str(high - cursor) if cursor is not None and available else None,
            state="uninitialized"
            if cursor is None
            else "ready"
            if available
            else "expired",
        )

    def overview(self) -> PipelineOverview:
        beat = self.repo.heartbeat()
        jobs = self.all()
        return PipelineOverview(
            kuma_available=bool(settings.UPTIME_KUMA_URL),
            online=bool(
                beat and datetime.now(UTC) - beat.seen_at < timedelta(seconds=60)
            ),
            heartbeat=beat.seen_at if beat else None,
            running=sum(j.status == "running" for j in jobs),
            failed=sum(j.status == "failed" for j in jobs),
            scheduled=sum(j.next_run is not None for j in jobs),
        )

    def _locked(self, pid: UUID) -> Pipeline:
        item = self.repo.lock(self.uid, pid)
        if not item:
            raise NotFound("Pipeline not found")
        if item.status == "running":
            if item.last_run and item.last_run >= utcnow() - RESERVATION:
                raise InvalidInput("Pipeline already running")
            _interrupt(self.repo, item)
            kuma.commit_results(self.repo.session, [item])
            return self._locked(pid)
        return item

    def _reserved(self, pid: UUID, started: datetime) -> Pipeline:
        """Lock the pipeline only while this run still holds its reservation."""
        item = self.repo.lock(self.uid, pid)
        if item is None or item.status != "running" or item.last_run != started:
            raise Conflict("This run lost its reservation. Check the pipeline history.")
        return item

    def schedule(self, pid: UUID, enabled: bool) -> Pipeline:
        item = self._locked(pid)
        item.next_run = None
        item.retry_count = 0
        if enabled and item.stream:
            self._check(item)
            item.next_run = datetime.now(UTC)
        elif enabled:
            if not item.interval_minutes:
                raise InvalidInput("Manual pipelines have no schedule")
            self._check(item)
            item.next_run = datetime.now(UTC) + timedelta(minutes=item.interval_minutes)
        return self._save(item)

    def reset_offset(self, pid: UUID) -> Pipeline:
        item = self._locked(pid)
        self._check(item)
        if not item.stream:
            raise InvalidInput("Only Kafka pipelines have offsets")
        item.next_offset = None
        item.next_run = None
        item.retry_count = 0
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
        self.repo.delete(self._locked(pid))
        self.repo.session.commit()

    def run(self, pid: UUID) -> Pipeline:
        item = self._locked(pid)
        return self._execute(item, "retry" if item.status == "failed" else "manual")

    def _finish(self, item: Pipeline) -> Pipeline:
        kuma.commit_results(self.repo.session, [item])
        return item

    def _batch(self, item: Pipeline, trigger: str) -> Pipeline:
        # Hold the row lock through this bounded transfer. A worker crash rolls
        # back the reservation, so another worker can replay the same event IDs.
        stream = StreamSource.model_validate(item.stream)
        started = monotonic()
        now = datetime.now(UTC)
        scheduled = item.next_run is not None
        if trigger == "scheduled" and item.retry_count:
            trigger = "retry"
        run = PipelineRun(
            pipeline_id=item.id,
            started_at=now,
            trigger=trigger,
            phase="checking access",
        )
        try:
            self._check(item)

            def writing() -> None:
                run.phase = "writing destination"

            run.phase = "reading source"
            count, cursor = ExecutionService(self.connectors).transfer_events(
                item.source_id,
                stream,
                item.next_offset or stream.start,
                stream.batch_size,
                item.destination_id,
                item.target,
                before_write=writing,
            )
        except Exception as exc:
            item.status = "failed"
            item.last_rows = None
            item.last_output = None
            item.next_run = None
            if isinstance(exc, (InvalidRecord, OffsetExpired)):
                item.last_error = str(exc)
            elif isinstance(exc, (AccessDenied, NotFound, InvalidInput)):
                item.last_error = "Check connector access and pipeline settings."
            else:
                item.last_error = (
                    "Destination write failed. Check the table columns and event_id primary key."
                    if run.phase == "writing destination"
                    else "Kafka read failed. Check broker availability, the partition and read permissions."
                )
                if scheduled and item.retry_count < 3:
                    delay = 15 * 2**item.retry_count
                    item.retry_count += 1
                    item.next_run = datetime.now(UTC) + timedelta(seconds=delay)
        else:
            if scheduled:
                item.next_run = datetime.now(UTC) + timedelta(seconds=15)
            if (
                not count
                and trigger == "scheduled"
                and item.next_offset == cursor
                and item.status == "succeeded"
            ):
                # Idle polling must not fill history or hide the last real batch.
                return self._finish(item)
            item.status = "succeeded"
            item.retry_count = 0
            item.last_error = None
            item.last_output = item.target
            item.last_rows = count
            item.next_offset = cursor
            run.phase = "completed"
        item.last_run = now
        run.duration_ms = round((monotonic() - started) * 1000)
        run.status = item.status
        run.next_offset = item.next_offset
        run.rows = item.last_rows
        run.output = item.last_output
        run.error = item.last_error
        self.repo.record(run)
        return self._finish(item)

    def _execute(self, item: Pipeline, trigger: str = "scheduled") -> Pipeline:
        if item.stream:
            return self._batch(item, trigger)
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
        pid, started_at = item.id, run.started_at

        def phase(label: str) -> None:
            self._reserved(pid, started_at)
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
            item = self._reserved(pid, started_at)
            item.status = "failed"
            item.last_error = (
                str(exc)
                if isinstance(exc, TransferInputError)
                else f"Transfer failed while {run.phase}. Inspect the destination before retrying."
            )
        else:
            item = self._reserved(pid, started_at)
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
        return self._finish(item)


def heartbeat(session: Session) -> None:
    PipelineRepository(session).beat(datetime.now(UTC))
    session.commit()


def run_due(session: Session) -> bool:
    recover_interrupted(session)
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
        kuma.commit_results(session, [item])
        return True
    actor = Principal(user_id=owner.id, is_superuser=owner.is_superuser)
    PipelineService(ConnectorService(ConnectorRepository(session), actor))._execute(
        item
    )
    return True
