from fastapi import APIRouter, Response

from app.modules.connectors.routes import Execution
from app.modules.connectors.schemas import QueryResult
from app.modules.execution.joins import JoinRequest

router = APIRouter(prefix="/joins", tags=["joins"])


@router.post("/")
def run_join(
    execution: Execution, body: JoinRequest, response: Response
) -> QueryResult:
    response.headers["Cache-Control"] = "no-store"
    return execution.join(body)
