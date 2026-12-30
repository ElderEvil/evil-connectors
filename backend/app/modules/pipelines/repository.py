from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlmodel import Session, col, select

from app.models import User
from app.modules.pipelines.models import Pipeline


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
