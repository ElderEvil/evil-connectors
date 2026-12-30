from fastapi import APIRouter

from app.api.routes import items, login, private, users, utils
from app.core.config import settings
from app.modules.connectors import routes as connectors
from app.modules.permissions import routes as permissions

api_router = APIRouter()
api_router.include_router(login.router)
api_router.include_router(users.router)
api_router.include_router(utils.router)
api_router.include_router(items.router)
api_router.include_router(connectors.router)
api_router.include_router(permissions.router)


if settings.FASTAPI_ENV == "development":
    api_router.include_router(private.router)

if settings.AI_ENABLED:
    from app.api.routes import ai

    api_router.include_router(ai.router)
