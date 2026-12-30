from base64 import urlsafe_b64decode, urlsafe_b64encode
from typing import Annotated
from uuid import UUID

from evillab_kit import InvalidInput
from fastapi import APIRouter, Depends, Query, Response

from app.modules.connectors.routes import Connectors
from app.modules.keyvalue.schemas import Expiry, KeyInfo, KeyPage, KeyPreview, KeyRef


def private(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/connectors/{connector_id}/redis",
    tags=["redis"],
    dependencies=[Depends(private)],
)


def decode(body: KeyRef) -> bytes:
    try:
        key = urlsafe_b64decode(body.key)
        if urlsafe_b64encode(key).decode() != body.key:
            raise ValueError
        return key
    except ValueError as exc:
        raise InvalidInput("Invalid Redis key identifier") from exc


@router.get("/keys")
def scan_keys(
    connectors: Connectors,
    connector_id: UUID,
    pattern: Annotated[str, Query(min_length=1, max_length=256)] = "*",
    cursor: Annotated[str, Query(pattern=r"^[0-9]{1,20}$")] = "0",
) -> KeyPage:
    if int(cursor) >= 2**64:
        raise InvalidInput("Invalid scan cursor")
    return connectors.key_value_for(connector_id).scan(pattern, int(cursor))


@router.post("/preview")
def preview_key(connectors: Connectors, connector_id: UUID, body: KeyRef) -> KeyPreview:
    return connectors.key_value_for(connector_id).preview(decode(body))


@router.put("/expiry")
def set_expiry(connectors: Connectors, connector_id: UUID, body: Expiry) -> KeyInfo:
    return connectors.key_value_for(connector_id, write=True).expire(
        decode(body), body.seconds
    )
