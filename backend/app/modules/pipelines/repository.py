from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col, select

from app.models import User
from app.modules.pipelines.models import Pipeline, PipelineRun, WorkerHeartbeat


@dataclass
class PipelineRepository:
    session: Session

    def list_for(self, uid: UUID):
        return self.session.exec(
            select(Pipeline)
            .where(Pipeline.user_id == uid)
            .order_by(col(Pipeline.id).desc())
        ).all()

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
