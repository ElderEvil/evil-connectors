from fastapi import Request
from fastapi.responses import JSONResponse

from app.modules.connectors.adapters import AdapterError
from app.modules.connectors.errors import (
    AccessDenied,
    ConnectorNotFound,
    DuplicateName,
    InvalidConnection,
)

_STATUS_CODES: dict[type[Exception], int] = {
    AdapterError: 400,
    AccessDenied: 403,
    ConnectorNotFound: 404,
    DuplicateName: 409,
    InvalidConnection: 422,
}


def connector_error_response(_request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=_STATUS_CODES[type(exc)], content={"detail": str(exc)}
    )
