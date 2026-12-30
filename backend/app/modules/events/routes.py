from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response

from app.modules.connectors.routes import Connectors
from app.modules.events.schemas import Browse, GroupPartition, Lag, Messages, Topic


def private(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/connectors/{connector_id}/kafka",
    tags=["events"],
    dependencies=[Depends(private)],
)


@router.get("/topics")
def list_topics(connectors: Connectors, connector_id: UUID) -> list[Topic]:
    return connectors.events_for(connector_id).topics()


@router.get("/messages")
def browse_messages(
    connectors: Connectors, connector_id: UUID, query: Annotated[Browse, Query()]
) -> Messages:
    return connectors.events_for(connector_id).messages(query)


@router.get("/groups")
def list_consumer_groups(connectors: Connectors, connector_id: UUID) -> list[str]:
    return connectors.events_for(connector_id).groups()


@router.get("/lag")
def consumer_lag(
    connectors: Connectors,
    connector_id: UUID,
    query: Annotated[GroupPartition, Query()],
) -> Lag:
    return connectors.events_for(connector_id).lag(query)
