from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from limits import RateLimitItemPerMinute
from limits.storage import MemoryStorage
from limits.strategies import FixedWindowRateLimiter

from app.modules.connectors.routes import Connectors
from app.modules.pipelines import jev
from app.modules.pipelines.schemas import (
    DestinationCheck,
    FailureAssessment,
    KumaResult,
    KumaTest,
    MetricWindow,
    PartitionLag,
    PipelineCreate,
    PipelineMetrics,
    PipelineOverview,
    PipelinePublic,
    RunPublic,
)
from app.modules.pipelines.service import PipelineService


class PipelineRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError as exc:
                # FastAPI includes the entire request in missing-field errors.
                # Keep field diagnostics without echoing SQL or Push links.
                errors = [
                    {"loc": error["loc"], "type": error["type"], "msg": error["msg"]}
                    for error in exc.errors()
                ]
                raise HTTPException(422, detail=errors) from None

        return handle


router = APIRouter(prefix="/pipelines", tags=["pipelines"], route_class=PipelineRoute)


def service(connectors: Connectors, response: Response) -> PipelineService:
    response.headers["Cache-Control"] = "no-store"
    return PipelineService(connectors)


Pipelines = Annotated[PipelineService, Depends(service)]


@router.get("/")
def list_pipelines(service: Pipelines) -> list[PipelinePublic]:
    return [
        PipelinePublic.model_validate(item, from_attributes=True)
        for item in service.all()
    ]


@router.post("/", status_code=201)
def create_pipeline(service: Pipelines, body: PipelineCreate) -> PipelinePublic:
    return PipelinePublic.model_validate(service.create(body), from_attributes=True)


_tests = FixedWindowRateLimiter(MemoryStorage())
_limit = RateLimitItemPerMinute(3)


@router.post("/kuma-test")
def test_kuma(service: Pipelines, body: KumaTest) -> KumaResult:
    if not _tests.hit(_limit, str(service.uid)):
        raise HTTPException(429, "Try again in a minute.")
    return KumaResult(accepted=service.test_kuma(body))


@router.post("/{pid}/run")
def run_pipeline(service: Pipelines, pid: UUID) -> PipelinePublic:
    return PipelinePublic.model_validate(service.run(pid), from_attributes=True)


@router.put("/{pid}/schedule")
def schedule_pipeline(service: Pipelines, pid: UUID, enabled: bool) -> PipelinePublic:
    return PipelinePublic.model_validate(
        service.schedule(pid, enabled), from_attributes=True
    )


@router.delete("/{pid}", status_code=204)
def delete_pipeline(service: Pipelines, pid: UUID) -> None:
    service.remove(pid)


@router.get("/{pid}/sql")
def review_pipeline(service: Pipelines, pid: UUID) -> str:
    return service.review(pid)


@router.get("/overview")
def pipeline_overview(service: Pipelines) -> PipelineOverview:
    return service.overview()


@router.get("/{pid}/history")
def pipeline_history(service: Pipelines, pid: UUID) -> list[RunPublic]:
    available = jev.enabled()
    return [
        RunPublic.model_validate(run, from_attributes=True).model_copy(
            update={"jev_available": available and run.status == "failed"}
        )
        for run in service.history(pid)
    ]


@router.put("/{pid}")
def update_pipeline(
    service: Pipelines, pid: UUID, body: PipelineCreate
) -> PipelinePublic:
    return PipelinePublic.model_validate(
        service.create(body, pid), from_attributes=True
    )


@router.post("/{pid}/reset-watermark")
def reset_watermark(service: Pipelines, pid: UUID) -> PipelinePublic:
    return PipelinePublic.model_validate(
        service.reset_watermark(pid), from_attributes=True
    )


@router.post("/{pid}/reset-offset")
def reset_pipeline_offset(service: Pipelines, pid: UUID) -> PipelinePublic:
    return PipelinePublic.model_validate(
        service.reset_offset(pid), from_attributes=True
    )


@router.get("/metrics")
def pipeline_metrics(
    service: Pipelines, window: MetricWindow = "24h", pid: UUID | None = None
) -> PipelineMetrics:
    return service.metrics(window, pid)


@router.get("/{pid}/lag")
def pipeline_lag(service: Pipelines, pid: UUID) -> PartitionLag:
    return service.lag(pid)


@router.post("/{pid}/history/{run_id}/diagnostics")
def check_pipeline_destination(
    service: Pipelines, pid: UUID, run_id: UUID
) -> DestinationCheck:
    return service.diagnose(pid, run_id)


@router.post("/{pid}/history/{run_id}/triage")
def triage_pipeline_run(
    service: Pipelines, pid: UUID, run_id: UUID
) -> FailureAssessment:
    try:
        return service.triage(pid, run_id)
    except jev.JevUnavailable:
        raise HTTPException(
            status_code=503, detail="Jev triage is unavailable"
        ) from None
