"""Intersect owned pipelines with both authorized endpoints."""

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID

from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_request
from sqlmodel import Session

from app.modules.connectors.repository import ConnectorRepository
from app.modules.connectors.service import ConnectorService
from app.modules.mcp.auth import ASSESS, PIPELINES, authorized
from app.modules.permissions.service import authenticate_key
from app.modules.pipelines.models import Pipeline
from app.modules.pipelines.service import PipelineService
from app.shared.principal import Principal


def session_keys(session: Session) -> set[UUID]:
    keys = get_http_request().headers.get("x-connector-keys", "").split(",")
    if len(keys) > 32:
        raise ToolError("Too many connector keys.")
    allowed = set[UUID]()
    for key in keys:
        actor = authenticate_key(session, key.strip())
        if not actor or actor.key_can_write or not actor.key_connector_id:
            raise ToolError("Supply valid read-only endpoint keys.")
        allowed.add(actor.key_connector_id)
    return allowed


@dataclass
class Inspection:
    jobs: PipelineService
    visible: list[Pipeline]
    can_assess: bool


@contextmanager
def pipelines(pid: UUID | None = None, scope: str = PIPELINES) -> Generator[Inspection]:
    with authorized(scope) as (session, access):
        # Extra headers must never extend a personal token's allowlist.
        allowed = set(access.ids) if access.key_id else session_keys(session)
        owner = Principal(access.uid, key_id=access.key_id)
        jobs = PipelineService(ConnectorService(ConnectorRepository(session), owner))
        visible = [
            item
            for item in jobs.all()
            if (pid is None or item.id == pid)
            and {item.source_id, item.destination_id} <= allowed
        ]
        if pid and not visible:
            raise ToolError("Pipeline is outside the configured scope.")
        yield Inspection(jobs, visible, ASSESS in access.scopes)
