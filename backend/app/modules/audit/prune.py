"""Run periodically from an operator-managed job."""

from sqlmodel import Session

from app.core.config import settings
from app.core.db import engine
from app.modules.audit.service import AuditService

if __name__ == "__main__":
    with Session(engine) as session:
        AuditService(session).prune(settings.AUDIT_RETENTION_DAYS)
