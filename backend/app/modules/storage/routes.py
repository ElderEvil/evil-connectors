from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from evillab_kit import InvalidInput
from fastapi import APIRouter, Query, Response, UploadFile
from fastapi.responses import StreamingResponse

from app.modules.connectors.routes import Connectors
from app.modules.dashboard.service import DashboardService
from app.modules.storage.preview import preview_object
from app.modules.storage.schemas import (
    Bucket,
    ETag,
    Key,
    ObjectDetails,
    ObjectPage,
    Preview,
    RenameRequest,
)

router = APIRouter(prefix="/connectors/{connector_id}/storage", tags=["storage"])
MAX_UPLOAD = 32 * 1024 * 1024


@router.get("/buckets")
def list_buckets(connector_id: UUID, connectors: Connectors) -> list[str]:
    names = connectors.storage_for(connector_id).buckets()
    DashboardService(connectors).remember_buckets(connector_id, len(names))
    return names


@router.get("/objects")
def list_objects(
    connector_id: UUID,
    connectors: Connectors,
    bucket: Bucket,
    prefix: Annotated[str, Query(max_length=1024)] = "",
    token: Annotated[str | None, Query(max_length=8192)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> ObjectPage:
    return connectors.storage_for(connector_id).objects(bucket, prefix, token, limit)


@router.get("/metadata")
def object_metadata(
    connector_id: UUID, connectors: Connectors, bucket: Bucket, key: Key
) -> ObjectDetails:
    return connectors.storage_for(connector_id).details(bucket, key)


@router.get("/preview")
def preview(
    connector_id: UUID, connectors: Connectors, bucket: Bucket, key: Key
) -> Preview:
    return preview_object(connectors.storage_for(connector_id), bucket, key)


@router.get(
    "/download",
    response_class=StreamingResponse,
    responses={
        200: {
            "content": {
                "application/octet-stream": {
                    "schema": {"type": "string", "format": "binary"}
                }
            }
        }
    },
)
def download_object(
    connector_id: UUID, connectors: Connectors, bucket: Bucket, key: Key
) -> StreamingResponse:
    storage = connectors.storage_for(connector_id)
    item = storage.details(bucket, key)
    name = quote(key.split("/")[-1] or "object", safe="")
    return StreamingResponse(
        storage.download(bucket, key, item.etag),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{name}",
            "Content-Length": str(item.size),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.post("/upload", status_code=201, max_body_size=MAX_UPLOAD + 65536)
def upload_object(
    connector_id: UUID,
    connectors: Connectors,
    bucket: Bucket,
    key: Key,
    file: UploadFile,
) -> Response:
    storage = connectors.storage_for(connector_id, write=True)
    data = file.file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise InvalidInput("Uploads are limited to 32 MiB")
    storage.upload(bucket, key, data)
    return Response(status_code=201)


@router.post("/rename", status_code=204)
def rename_object(
    connector_id: UUID, connectors: Connectors, bucket: Bucket, request: RenameRequest
) -> Response:
    storage = connectors.storage_for(connector_id, write=True)
    if request.key == request.destination:
        raise InvalidInput("Choose a different destination")
    storage.rename(bucket, request.key, request.destination, request.etag)
    return Response(status_code=204)


@router.delete("/objects", status_code=204)
def delete_object(
    connector_id: UUID,
    connectors: Connectors,
    bucket: Bucket,
    key: Key,
    etag: ETag,
) -> Response:
    connectors.storage_for(connector_id, write=True).delete(bucket, key, etag)
    return Response(status_code=204)
