"""Pull one fresh, bounded Linux metrics snapshot from an authenticated HTTPS source."""

import time
from dataclasses import dataclass

import httpx

from app.modules.connectors.adapters.base import AdapterError, ConnectionConfig
from app.modules.connectors.health_schemas import HealthSnapshot, Measurements
from app.modules.connectors.schemas import ConnectionTestResult

MAX_BYTES = 8192
MAX_AGE = 120


class InvalidSnapshot(AdapterError):
    def __init__(self) -> None:
        super().__init__("Invalid Linux health snapshot.")


@dataclass
class LinuxHealthAdapter:
    config: ConnectionConfig

    def read(self) -> Measurements:
        if not self.config.endpoint or not self.config.password:
            raise AdapterError("Configure a Linux health source and token.")
        try:
            with httpx.stream(
                "GET",
                self.config.endpoint,
                headers={
                    "Authorization": f"Bearer {self.config.password}",
                    "Accept": "application/json",
                    "Accept-Encoding": "identity",
                    "Cache-Control": "no-cache, no-store",
                },
                timeout=8,
                trust_env=False,
                follow_redirects=False,
            ) as response:
                if response.status_code != 200:
                    raise AdapterError("Linux health source unavailable.")
                if (
                    response.headers.get("content-encoding", "identity").lower()
                    != "identity"
                ):
                    raise InvalidSnapshot
                body = bytearray()
                for chunk in response.iter_bytes():
                    if len(body) + len(chunk) > MAX_BYTES:
                        raise InvalidSnapshot
                    body.extend(chunk)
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
