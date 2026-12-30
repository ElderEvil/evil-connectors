from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlmodel import Session, col, delete, select

from app.modules.execution.models import ActiveQuery


@dataclass
class ActivityRepository:
    session: Session
    uid: UUID

    def start(self, cid: UUID, write: bool) -> UUID:
        now = datetime.now(UTC)
        self.session.exec(
            delete(ActiveQuery).where(
                col(ActiveQuery.user_id) == self.uid,
                col(ActiveQuery.started_at) < now - timedelta(hours=1),
            )
        )
        query = ActiveQuery(
            user_id=self.uid, connector_id=cid, started_at=now, write=write
        )
        self.session.add(query)
        return query.id

    def finish(self, qid: UUID) -> None:
        self.session.exec(
            delete(ActiveQuery).where(
                col(ActiveQuery.id) == qid, col(ActiveQuery.user_id) == self.uid
            )
        )

    def active(self, cid: UUID):
        return self.session.exec(
            select(ActiveQuery)
            .where(
                ActiveQuery.connector_id == cid,
                col(ActiveQuery.user_id) == self.uid,
                col(ActiveQuery.started_at) > datetime.now(UTC) - timedelta(hours=1),
            )
            .order_by(col(ActiveQuery.started_at))
            .limit(20)
        ).all()
