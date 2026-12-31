"""Authenticate every stateless MCP request independently of FastAPI Depends."""

from collections.abc import Generator
from contextlib import contextmanager
from uuid import UUID

from fastapi import HTTPException
from fastmcp.exceptions import ToolError
from fastmcp.server.auth import AccessToken, TokenVerifier
from fastmcp.server.dependencies import get_access_token, get_http_request
from sqlmodel import Session
from starlette.concurrency import run_in_threadpool

from app.core.db import engine
from app.modules.connectors.routes import get_connector_service
from app.modules.connectors.service import ConnectorService
from app.modules.permissions.service import authenticate_key
from app.modules.pipelines.models import Pipeline
from app.modules.pipelines.service import PipelineService

CATALOG = "connector:read"
PIPELINES = "pipelines:inspect"


def _verify(token: str) -> AccessToken | None:
    with Session(engine) as session:
        try:
            actor = get_connector_service(session, token).principal
        except HTTPException:
            return None
        if actor.key_can_write:
            return None
        return AccessToken(
            token=token,
            client_id=str(actor.key_id or actor.user_id),
            scopes=[CATALOG if actor.key_id else PIPELINES],
        )


class ConnectorVerifier(TokenVerifier):
    async def verify_token(self, token: str) -> AccessToken | None:
        return await run_in_threadpool(_verify, token)


@contextmanager
def connectors(scope: str = CATALOG) -> Generator[ConnectorService]:
    token = get_access_token()
    if not token or scope not in token.scopes:
        raise ToolError("Access denied.")
    with Session(engine) as session:
        service = get_connector_service(session, token.token)
        actor = service.principal
        if actor.key_can_write or (actor.key_id is not None) != (scope == CATALOG):
            raise ToolError("Access denied.")
        yield service


@contextmanager
def pipelines(
    pid: UUID | None = None,
) -> Generator[tuple[PipelineService, list[Pipeline]]]:
    """Require owner authentication plus an explicit read key for each endpoint."""
    with connectors(PIPELINES) as service:
        keys = get_http_request().headers.get("x-connector-keys", "").split(",")
        if len(keys) > 32:
            raise ToolError("Too many connector keys.")
        allowed = set[UUID]()
        for key in keys:
            actor = authenticate_key(service.repository.session, key.strip())
            if not actor or actor.key_can_write or not actor.key_connector_id:
                raise ToolError("Supply valid read-only endpoint keys.")
            allowed.add(actor.key_connector_id)
        jobs = PipelineService(service)
        visible = [
            item
            for item in jobs.all()
            if (pid is None or item.id == pid)
            and {item.source_id, item.destination_id} <= allowed
        ]
        if pid and not visible:
            raise ToolError("Pipeline is outside the configured scope.")
        yield jobs, visible
