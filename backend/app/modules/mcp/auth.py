"""Resolve MCP scopes on every stateless request, including tool discovery."""

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException
from fastmcp.exceptions import ToolError
from fastmcp.server.auth import AccessToken, TokenVerifier
from fastmcp.server.dependencies import get_access_token
from sqlmodel import Session
from starlette.concurrency import run_in_threadpool

from app.core.db import engine
from app.modules.connectors.repository import ConnectorRepository
from app.modules.connectors.routes import get_connector_service
from app.modules.connectors.service import ConnectorService
from app.modules.tokens.service import PREFIX, authenticate_personal
from app.shared.principal import Principal

DISCOVER = "connector:list"
CATALOG = "connector:read"
QUERY = "sql:query"
PIPELINES = "pipelines:inspect"
ASSESS = "jev:assess"


@dataclass(frozen=True)
class Access:
    uid: UUID
    key_id: UUID | None
    ids: list[UUID]
    scopes: list[str]

    def connector(self, session: Session, cid: UUID) -> ConnectorService:
        if not self.key_id or cid not in self.ids:
            raise ToolError("Connection is outside the token scope.")
        actor = Principal(self.uid, key_id=self.key_id, key_connector_id=cid)
        return ConnectorService(ConnectorRepository(session), actor)


def resolve(session: Session, token: str) -> Access | None:
    if token.startswith(PREFIX):
        verified = authenticate_personal(session, token)
        if not verified:
            return None
        personal, ids = verified
        scopes = []
        if personal.catalog or personal.query:
            scopes.append(DISCOVER)
        if personal.catalog:
            scopes.append(CATALOG)
        if personal.query:
            scopes.append(QUERY)
        if personal.pipelines:
            scopes.append(PIPELINES)
            if personal.assess:
                scopes.append(ASSESS)
        return Access(personal.user_id, personal.id, ids, scopes)
    try:
        actor = get_connector_service(session, token).principal
    except HTTPException:
        return None
    if actor.key_can_write:
        return None
    if actor.key_connector_id:
        return Access(
            actor.user_id,
            actor.key_id,
            [actor.key_connector_id],
            [DISCOVER, CATALOG, QUERY],
        )
    return Access(actor.user_id, None, [], [PIPELINES, ASSESS])


def _verify(token: str) -> AccessToken | None:
    with Session(engine) as session:
        access = resolve(session, token)
        if not access:
            return None
        return AccessToken(
            token=token,
            client_id=str(access.key_id or access.uid),
            scopes=access.scopes,
        )


class ConnectorVerifier(TokenVerifier):
    async def verify_token(self, token: str) -> AccessToken | None:
        return await run_in_threadpool(_verify, token)


@contextmanager
def authorized(scope: str) -> Generator[tuple[Session, Access]]:
    token = get_access_token()
    if not token or scope not in token.scopes:
        raise ToolError("Access denied.")
    with Session(engine) as session:
        access = resolve(session, token.token)
        if not access or scope not in access.scopes:
            raise ToolError("Access denied.")
        yield session, access


@contextmanager
def connectors(cid: UUID, scope: str = CATALOG) -> Generator[ConnectorService]:
    with authorized(scope) as (session, access):
        yield access.connector(session, cid)
