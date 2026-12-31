from datetime import datetime
from uuid import UUID

from sqlalchemy import update
from sqlmodel import Session, col, delete, select

from app.modules.audit.models import AuditEvent


class AuditRepository:
    def __init__(self, session: Session):
        self.session = session

    def add(self, event: AuditEvent) -> UUID:
        self.session.add(event)
        return event.id

    def finish(self, event_id: UUID, success: bool, rows: int | None) -> None:
        self.session.connection().execute(
            update(AuditEvent)
            .where(col(AuditEvent.id) == event_id)
            .values(success=success, rows=rows)
        )

    def recent(
        self, connector_id: UUID | None, key_id: UUID | None, skip: int, limit: int
    ):
        query = select(AuditEvent)
        if connector_id is not None:
            query = query.where(AuditEvent.connector_id == connector_id)
        if key_id is not None:
            query = query.where(AuditEvent.key_id == key_id)
        return self.session.exec(
            query.order_by(
                col(AuditEvent.occurred_at).desc(), col(AuditEvent.id).desc()
            )
            .offset(skip)
            .limit(limit)
        ).all()

    def prune(self, before: datetime) -> None:
        self.session.exec(
            delete(AuditEvent).where(col(AuditEvent.occurred_at) < before)
        )
