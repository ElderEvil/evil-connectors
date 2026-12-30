from uuid import UUID

from fastapi import APIRouter, Depends, Response

from app.modules.connectors.routes import Connectors
from app.modules.documents.schemas import DocumentPage, FindDocuments


def private(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/connectors/{connector_id}/mongodb",
    tags=["documents"],
    dependencies=[Depends(private)],
)


@router.get("/collections")
def list_collections(connectors: Connectors, connector_id: UUID) -> list[str]:
    return connectors.documents_for(connector_id).collections()


@router.post("/find")
def find_documents(
    connectors: Connectors, connector_id: UUID, body: FindDocuments
) -> DocumentPage:
    return connectors.documents_for(connector_id).find_documents(body)
