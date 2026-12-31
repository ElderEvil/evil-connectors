import logging
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from evillab_kit import get_request_id, utcnow
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session

from app.modules.audit.models import AuditEvent
from app.modules.audit.repository import AuditRepository
from app.shared.principal import Principal


def request_uuid() -> UUID | None:
    # The caller may supply X-Request-ID. Never persist arbitrary header text.
    try:
        return UUID(get_request_id() or "")
    except ValueError:
        return None


class AuditService:
    def __init__(self, session: Session):
        self.repo = AuditRepository(session)

    def access(
        self,
        actor: Principal,
        cid: UUID,
        action: Literal[
            "grant.created",
            "grant.changed",
            "grant.revoked",
            "key.issued",
            "key.revoked",
            "token.issued",
            "token.revoked",
        ],
        *,
        key_id: UUID | None = None,
        grantee_id: UUID | None = None,
        can_write: bool | None = None,
        previous_write: bool | None = None,
        expires_at: datetime | None = None,
    ) -> None:
        # Commit together with the permission mutation.
        self.repo.add(
            AuditEvent(
                actor_id=actor.user_id,
                connector_id=cid,
                request_id=request_uuid(),
                action=action,
                key_id=key_id,
                grantee_id=grantee_id,
                can_write=can_write,
                previous_write=previous_write,
                expires_at=expires_at,
                success=True,
            )
        )

    def start(self, actor: Principal, cid: UUID, write: bool) -> UUID:
        event_id = self.repo.add(
            AuditEvent(
                actor_id=actor.user_id,
                connector_id=cid,
                request_id=request_uuid(),
                action="sql.execute" if write else "sql.query",
                key_id=actor.key_id,
            )
        )
        self.repo.session.commit()
        return event_id

    def finish(self, event_id: UUID, success: bool, rows: int | None) -> None:
        try:
            self.repo.finish(event_id, success, rows)
            self.repo.session.commit()
        except SQLAlchemyError:
            # A committed external write must never be reported as safe to retry.
            self.repo.session.rollback()
            logging.error("Audit outcome unavailable for event %s", event_id)

    def prune(self, days: int) -> None:
        if days < 1:
            raise ValueError("Retention must be positive")
        self.repo.prune(utcnow() - timedelta(days=days))
        self.repo.session.commit()
