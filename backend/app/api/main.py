from fastapi import APIRouter

from app.api.routes import items, login, private, users, utils
from app.core.config import settings
from app.modules.audit import routes as audit
from app.modules.connectors import routes as connectors
from app.modules.dashboard import routes as dashboard
from app.modules.documents import routes as documents
from app.modules.events import live as live_events
from app.modules.events import routes as events
from app.modules.execution import live
from app.modules.execution import routes as execution
from app.modules.keyvalue import routes as keyvalue
from app.modules.permissions import routes as permissions
from app.modules.pipelines import routes as pipelines
from app.modules.storage import routes as storage
from app.modules.tokens import routes as tokens

api_router = APIRouter()
api_router.include_router(login.router)
api_router.include_router(users.router)
api_router.include_router(utils.router)
api_router.include_router(items.router)
api_router.include_router(audit.router)
api_router.include_router(connectors.router)
api_router.include_router(dashboard.router)
api_router.include_router(documents.router)
api_router.include_router(events.router)
api_router.include_router(live_events.router)
api_router.include_router(keyvalue.router)
api_router.include_router(execution.router)
api_router.include_router(live.router)
api_router.include_router(permissions.router)
api_router.include_router(pipelines.router)
api_router.include_router(storage.router)
api_router.include_router(tokens.router)


if settings.FASTAPI_ENV == "development":
    api_router.include_router(private.router)

if settings.AI_ENABLED:
    from app.api.routes import ai

    api_router.include_router(ai.router)
