"""Authenticate every batch without keeping a database session open while waiting."""

import asyncio
from uuid import UUID

from evillab_kit import DomainError
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from sqlmodel import Session
from starlette.concurrency import run_in_threadpool

from app.api.deps import get_current_user
from app.api.sockets import session_token
from app.core.db import engine
from app.modules.connectors.adapters.base import AdapterError
from app.modules.connectors.adapters.kafka import KafkaAdapter, OffsetExpired
from app.modules.connectors.repository import ConnectorRepository
from app.modules.connectors.service import ConnectorService
from app.modules.events.schemas import Follow
from app.shared.principal import Principal

router = APIRouter()


def _authorized(token: str, connector_id: UUID) -> KafkaAdapter:
    with Session(engine) as session:
        user = get_current_user(session, token)
        service = ConnectorService(
            ConnectorRepository(session),
            Principal(user_id=user.id, is_superuser=user.is_superuser),
        )
        return service.events_for(connector_id)


@router.websocket("/connectors/{connector_id}/kafka/live")
async def follow_partition(socket: WebSocket, connector_id: UUID) -> None:
    try:
        token = await session_token(socket)
        raw = await asyncio.wait_for(socket.receive_text(), 5)
        if len(raw) > 1024:
            raise HTTPException(status_code=400)
        query = Follow.model_validate_json(raw, extra="forbid")
        adapter = await run_in_threadpool(_authorized, token, connector_id)
        stream = adapter.follow(query)
        try:
            while True:
                batch = await run_in_threadpool(stream.__next__)
                # A grant, credential or broker may have changed during the read.
                current = await run_in_threadpool(_authorized, token, connector_id)
                if current.options != adapter.options:
                    raise HTTPException(status_code=403)
                await asyncio.wait_for(socket.send_text(batch.model_dump_json()), 5)
                if await asyncio.wait_for(socket.receive_text(), 30) != "next":
                    raise HTTPException(status_code=400)
                await asyncio.sleep(0.5)
        finally:
            await run_in_threadpool(stream.close)
    except WebSocketDisconnect:
        return
    except OffsetExpired:
        await socket.close(code=4009)
    except AdapterError:
        await socket.close(code=1011)
    except HTTPException, DomainError, ValueError, KeyError, TimeoutError:
        await socket.close(code=1008)
