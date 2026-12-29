from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response

from app.modules.connectors.routes import Connectors
from app.modules.permissions.schemas import (
    AccessList,
    GrantPublic,
    GrantRequest,
    IssuedKey,
    KeyRequest,
)
from app.modules.permissions.service import AccessService

router = APIRouter(prefix="/connectors/{connector_id}", tags=["access"])


def get_access(connectors: Connectors, connector_id: UUID) -> AccessService:
    return connectors.access(connector_id)


Access = Annotated[AccessService, Depends(get_access)]


@router.get("/access")
def list_access(access: Access) -> AccessList:
    return access.list_access()


@router.put("/grants")
def grant_access(access: Access, body: GrantRequest) -> GrantPublic:
    return access.grant(body)


@router.delete("/grants/{user_id}", status_code=204)
def revoke_access(access: Access, user_id: UUID) -> None:
    access.revoke_grant(user_id)


@router.post("/keys", status_code=201)
def create_key(access: Access, body: KeyRequest, response: Response) -> IssuedKey:
    response.headers["Cache-Control"] = "no-store"
    return access.issue(body)


@router.delete("/keys/{key_id}", status_code=204)
def revoke_key(access: Access, key_id: UUID) -> None:
    access.revoke_key(key_id)
