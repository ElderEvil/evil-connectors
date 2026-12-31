from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import func
from sqlalchemy import select as sa_select
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col, select, update

from app.models import User
from app.modules.pipelines.models import Pipeline, PipelineRun, WorkerHeartbeat


@dataclass
class PipelineRepository:
    session: Session

    def record_delivery(self, pid: UUID, attempt: UUID, failed: bool) -> None:
        self.session.exec(
            update(Pipeline)
            .where(col(Pipeline.id) == pid, col(Pipeline.kuma_attempt) == attempt)
            .values(kuma_delivery_failed=failed)
        )

    def list_for(self, uid: UUID):
        return self.session.exec(
            select(Pipeline)
            .where(Pipeline.user_id == uid)
            .order_by(col(Pipeline.id).desc())
        ).all()

    def find(self, uid: UUID, pid: UUID) -> Pipeline | None:
        return self.session.exec(
            select(Pipeline).where(Pipeline.user_id == uid, Pipeline.id == pid)
        ).first()

    def metrics(
        self,
        uid: UUID,
        pid: UUID | None,
        start: datetime,
        end: datetime,
        step: timedelta,
    ):
        # Aggregate in Postgres. The history dialog only fetches the last 100 runs.
        run = PipelineRun
        bucket = func.date_bin(step, col(run.started_at), start)
        success = col(run.status) == "succeeded"
        failure = col(run.status) == "failed"
        query = (
            sa_select(
                bucket,
                func.count().filter(success),
                func.count().filter(failure),
                func.coalesce(func.sum(col(run.rows)).filter(success), 0),
                func.coalesce(func.sum(col(run.duration_ms)), 0),
                func.count(col(run.duration_ms)),
            )
            .select_from(run)
            .join(Pipeline)
            .where(
                col(Pipeline.user_id) == uid,
                col(run.started_at) >= start,
                col(run.started_at) < end,
                success | failure,
            )
            .group_by(bucket)
        )
        if pid is not None:
            query = query.where(col(Pipeline.id) == pid)
        return self.session.connection().execute(query).all()

    def lock(self, uid: UUID, pid: UUID):
        return self.session.exec(
            select(Pipeline)
            .where(Pipeline.user_id == uid, Pipeline.id == pid)
            .with_for_update()
        ).first()

    def due(self, now: datetime):
        return self.session.exec(
            select(Pipeline)
            .where(col(Pipeline.next_run) <= now)
            .order_by(col(Pipeline.next_run))
            .limit(1)
            .with_for_update(skip_locked=True)
        ).first()

    def abandoned(self, before: datetime):
        return self.session.exec(
            select(Pipeline)
            .where(Pipeline.status == "running", col(Pipeline.last_run) < before)
            .with_for_update(skip_locked=True)
        ).all()

    def latest_run(self, item: Pipeline):
        return self.session.exec(
            select(PipelineRun).where(
                PipelineRun.pipeline_id == item.id,
                PipelineRun.started_at == item.last_run,
            )
        ).first()

    def owner(self, uid: UUID):
        return self.session.get(User, uid)

    def save(self, item: Pipeline) -> None:
        self.session.add(item)

    def delete(self, item: Pipeline) -> None:
        self.session.delete(item)

    def history(self, uid: UUID, pid: UUID):
        return self.session.exec(
            select(PipelineRun)
            .join(Pipeline)
            .where(Pipeline.user_id == uid, Pipeline.id == pid)
            .order_by(col(PipelineRun.id).desc())
            .limit(100)
        ).all()

    def find_run(self, pid: UUID, run_id: UUID):
        return self.session.exec(
            select(PipelineRun).where(
                PipelineRun.pipeline_id == pid, PipelineRun.id == run_id
            )
        ).first()

    def lock_run(self, pid: UUID, run_id: UUID):
        return self.session.exec(
            select(PipelineRun)
            .where(PipelineRun.pipeline_id == pid, PipelineRun.id == run_id)
            .execution_options(populate_existing=True)
            .with_for_update()
        ).first()

    def previous_attempts(self, run: PipelineRun):
        return self.session.exec(
            select(PipelineRun.status, PipelineRun.phase)
            .where(
                PipelineRun.pipeline_id == run.pipeline_id,
                col(PipelineRun.started_at) < run.started_at,
                col(PipelineRun.status).in_(["failed", "succeeded"]),
            )
            .order_by(col(PipelineRun.started_at).desc(), col(PipelineRun.id).desc())
            .limit(5)
        ).all()

    def heartbeat(self):
        return self.session.get(WorkerHeartbeat, 1)

    def beat(self, now: datetime):
        self.session.exec(
            insert(WorkerHeartbeat)
            .values(id=1, seen_at=now)
            .on_conflict_do_update(index_elements=["id"], set_={"seen_at": now})
        )

    def record(self, run: PipelineRun):
        self.session.add(run)

    def progress(self, uid: UUID):
        return self.session.exec(
            select(Pipeline.id, Pipeline.status, Pipeline.last_run, PipelineRun.phase)
            .select_from(Pipeline)
            .outerjoin(
                PipelineRun,
                (col(PipelineRun.pipeline_id) == Pipeline.id)
                & (col(PipelineRun.started_at) == Pipeline.last_run),
            )
            .where(Pipeline.user_id == uid)
            .order_by(col(Pipeline.id).desc())
            .limit(100)
        ).all()
