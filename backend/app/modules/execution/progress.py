"""Read-only activity snapshots. No session or queue is held between frames."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlmodel import Session

from app.api.deps import get_current_user
from app.core.db import engine
from app.modules.connectors.repository import ConnectorRepository
from app.modules.connectors.service import ConnectorService
from app.modules.execution.repository import ActivityRepository
from app.modules.pipelines.repository import PipelineRepository
from app.shared.principal import Principal


def snapshot(token: str, connector_id: UUID | None) -> dict:
    if token.startswith("ec_"):
        raise HTTPException(status_code=403)
    with Session(engine) as session:
        user = get_current_user(session, token)
        now = datetime.now(UTC)
        if connector_id is not None:
            service = ConnectorService(
                ConnectorRepository(session),
                Principal(user_id=user.id, is_superuser=user.is_superuser),
            )
            service.read_connector(connector_id)
            active = ActivityRepository(session, user.id).active(connector_id)
            return {
                "queries": [
                    {
                        "write": q.write,
                        "seconds": max(0, int((now - q.started_at).total_seconds())),
                    }
                    for q in active
                ]
            }
        jobs = PipelineRepository(session).progress(user.id)
        return {
            "pipelines": [
                {
                    "id": str(pid),
                    "status": status,
                    "phase": phase,
                    "started": started.isoformat() if started else None,
                    "seconds": max(0, int((now - started).total_seconds()))
                    if status == "running" and started
                    else None,
                }
                for pid, status, started, phase in jobs
            ]
        }
