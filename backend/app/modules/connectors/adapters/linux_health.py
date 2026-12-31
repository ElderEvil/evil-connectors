"""Pull one fresh, bounded Linux metrics snapshot from an authenticated HTTPS source."""

import asyncio
import time
from dataclasses import dataclass

import httpx

from app.modules.connectors.adapters.base import AdapterError, ConnectionConfig
from app.modules.connectors.health_schemas import HealthSnapshot, Measurements
from app.modules.connectors.schemas import ConnectionTestResult

MAX_BYTES = 8192
MAX_AGE = 120
FETCH_TIMEOUT = 8.0


class InvalidSnapshot(AdapterError):
    def __init__(self) -> None:
        super().__init__("Invalid Linux health snapshot.")


async def _fetch(endpoint: str, password: str) -> bytearray:
    # A per-read timeout alone restarts whenever the source sends another byte.
    loop = asyncio.get_running_loop()
    deadline = loop.time() + FETCH_TIMEOUT
    async with (
        asyncio.timeout_at(deadline),
        httpx.AsyncClient(
            timeout=FETCH_TIMEOUT, trust_env=False, follow_redirects=False
        ) as client,
        client.stream(
            "GET",
            endpoint,
            headers={
                "Authorization": f"Bearer {password}",
                "Accept": "application/json",
                "Accept-Encoding": "identity",
                "Cache-Control": "no-cache, no-store",
            },
        ) as response,
    ):
        if response.status_code != 200:
            raise AdapterError("Linux health source unavailable.")
        if response.headers.get("content-encoding", "identity").lower() != "identity":
            raise InvalidSnapshot
        body = bytearray()
        async for chunk in response.aiter_bytes():
            if loop.time() >= deadline:
                raise TimeoutError
            if len(body) + len(chunk) > MAX_BYTES:
                raise InvalidSnapshot
            body.extend(chunk)
        return body


@dataclass
class LinuxHealthAdapter:
    config: ConnectionConfig

    def read(self) -> Measurements:
        if not self.config.endpoint or not self.config.password:
            raise AdapterError("Configure a Linux health source and token.")
        try:
            body = asyncio.run(_fetch(self.config.endpoint, self.config.password))
            snapshot = HealthSnapshot.model_validate_json(body)
        except httpx.HTTPError, httpx.InvalidURL, OSError:
            raise AdapterError("Linux health source unavailable.") from None
        except ValueError:
            raise InvalidSnapshot from None
        if not -5 <= time.time() - snapshot.captured_at <= MAX_AGE:
            raise AdapterError("Linux health snapshot is not current.")
        values = snapshot.model_dump(exclude={"captured_at"})
        if all(v is None for v in values.values()):
            raise AdapterError("No Linux health measurements available.")
        return Measurements(**values)

    def test_connection(self) -> ConnectionTestResult:
        try:
            self.read()
        except AdapterError as exc:
            return ConnectionTestResult(ok=False, message=str(exc))
        return ConnectionTestResult(ok=True, message="Linux health snapshot available.")
