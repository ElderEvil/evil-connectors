from fastapi import APIRouter, Response

from app.modules.connectors.routes import Execution
from app.modules.connectors.schemas import QueryResult
from app.modules.execution.comparison import ComparisonRequest, ComparisonResult
from app.modules.execution.joins import JoinRequest

router = APIRouter()


@router.post("/joins/", tags=["joins"])
def run_join(
    execution: Execution, body: JoinRequest, response: Response
) -> QueryResult:
    response.headers["Cache-Control"] = "no-store"
    return execution.join(body)


@router.post("/compare", tags=["comparison"])
def compare(
    execution: Execution, body: ComparisonRequest, response: Response
) -> ComparisonResult:
    response.headers["Cache-Control"] = "no-store"
    return execution.compare(body)
