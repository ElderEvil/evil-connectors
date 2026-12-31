from typing import Annotated
from uuid import UUID

from evillab_kit import Pagination
from fastapi import APIRouter, Depends, Query, Response

from app.api.deps import SessionDep, get_current_active_superuser
from app.modules.audit.models import AuditEvent
from app.modules.audit.repository import AuditRepository

router = APIRouter(
    prefix="/audit",
    tags=["audit"],
    dependencies=[Depends(get_current_active_superuser)],
)


class AuditFilter(Pagination):
    connector_id: UUID | None = None
    key_id: UUID | None = None


@router.get("/")
def list_audit_events(
    session: SessionDep, response: Response, filters: Annotated[AuditFilter, Query()]
) -> list[AuditEvent]:
    response.headers["Cache-Control"] = "no-store"
    return list(
        AuditRepository(session).recent(
            filters.connector_id, filters.key_id, filters.skip, filters.limit
        )
    )
