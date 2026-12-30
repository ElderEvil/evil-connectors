"""Session sockets use a first-frame token so credentials stay out of URLs."""

import asyncio

from fastapi import HTTPException, WebSocket

from app.core.config import settings


async def session_token(socket: WebSocket) -> str:
    origin = socket.headers.get("origin")
    host = socket.headers.get("host")
    if origin and origin not in {
        settings.FRONTEND_HOST.rstrip("/"),
        f"https://{host}",
        f"http://{host}",
    }:
        raise HTTPException(status_code=403)
    await socket.accept()
    token = await asyncio.wait_for(socket.receive_text(), 5)
    if not token or len(token) > 4096 or token.startswith("ec_"):
        raise HTTPException(status_code=403)
    return token
