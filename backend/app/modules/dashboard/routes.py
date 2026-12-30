from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response

from app.modules.connectors.routes import Connectors
from app.modules.dashboard.schemas import Bookmark, Dashboard, SaveRequest
from app.modules.dashboard.service import DashboardService

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def service(connectors: Connectors, response: Response) -> DashboardService:
    response.headers["Cache-Control"] = "no-store"
    return DashboardService(connectors)


Overview = Annotated[DashboardService, Depends(service)]


@router.get("")
def read_dashboard(dashboard: Overview) -> Dashboard:
    return dashboard.overview()


@router.post("/connections/{connector_id}/visit", status_code=204)
def visit_connection(dashboard: Overview, connector_id: UUID) -> None:
    dashboard.update(connector_id)


@router.put("/connections/{connector_id}/pin", status_code=204)
def pin_connection(dashboard: Overview, connector_id: UUID, pinned: bool) -> None:
    dashboard.update(connector_id, pinned=pinned)


@router.delete("/history", status_code=204)
def clear_history(dashboard: Overview) -> None:
    dashboard.clear()


@router.post("/connections/{connector_id}/queries", status_code=201)
def save_query(dashboard: Overview, connector_id: UUID, body: SaveRequest) -> Bookmark:
    return dashboard.save(connector_id, body)


@router.get("/connections/{connector_id}/queries/{query_id}")
def load_query(dashboard: Overview, connector_id: UUID, query_id: UUID) -> SaveRequest:
    return dashboard.load(query_id, connector_id)


@router.delete("/queries/{query_id}", status_code=204)
def delete_query(dashboard: Overview, query_id: UUID) -> None:
    dashboard.remove(query_id)


@router.put("/queries/{query_id}")
def edit_query(dashboard: Overview, query_id: UUID, body: SaveRequest) -> Bookmark:
    return dashboard.edit(query_id, body)
