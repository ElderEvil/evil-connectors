"""Session-only activity socket with one outstanding snapshot per client."""

import asyncio
from uuid import UUID

from evillab_kit import DomainError
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.modules.execution.progress import snapshot

router = APIRouter()


@router.websocket("/live")
async def live(socket: WebSocket, connector_id: UUID | None = None) -> None:
    origin = socket.headers.get("origin")
    host = socket.headers.get("host")
    if origin and origin not in {
        settings.FRONTEND_HOST.rstrip("/"),
        f"https://{host}",
        f"http://{host}",
    }:
        await socket.close(code=1008)
        return
    await socket.accept()
    try:
        token = await asyncio.wait_for(socket.receive_text(), 5)
        if not token or len(token) > 4096:
            await socket.close(code=1008)
            return
        while True:
            frame = await run_in_threadpool(snapshot, token, connector_id)
            await asyncio.wait_for(socket.send_json(frame), 5)
            if await asyncio.wait_for(socket.receive_text(), 30) != "next":
                await socket.close(code=1008)
                return
            await asyncio.sleep(1)
    except WebSocketDisconnect:
        return
    except HTTPException, DomainError, TimeoutError, KeyError:
        await socket.close(code=1008)
