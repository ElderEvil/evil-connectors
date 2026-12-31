"""Transport and credential boundary for the stdio process."""

import json
import os
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel

MAX_BYTES = 512 * 1024


def _read(path: Path) -> str:
    try:
        with path.open(encoding="utf-8") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > 65536:
                raise ValueError
            if os.name == "posix" and (
                info.st_uid != os.getuid() or info.st_mode & 0o077
            ):
                raise ValueError
            return stream.read().strip()
    except OSError, ValueError:
        raise ToolError(
            "Check that the credential file exists and is private (chmod 600)."
        ) from None


@dataclass(frozen=True)
class Config:
    origin: str
    keys_file: Path
    session_file: Path | None = None
    enable_jev: bool = False

    def __post_init__(self) -> None:
        try:
            url = httpx.URL(self.origin)
        except httpx.InvalidURL:
            raise ValueError("Invalid EC_MCP_URL") from None
        local = url.scheme == "http" and url.host in ("127.0.0.1", "localhost", "::1")
        if (
            not url.host
            or not (url.scheme == "https" or local)
            or url.userinfo
            or url.raw_path != b"/"
            or url.fragment
        ):
            raise ValueError(
                "EC_MCP_URL must be an HTTPS origin or loopback HTTP origin."
            )
        if self.enable_jev and not self.session_file:
            raise ValueError("Jev requires a pipeline session.")

    @classmethod
    def from_env(cls) -> Config:
        try:
            origin = os.environ["EC_MCP_URL"]
            keys = os.environ["EC_MCP_KEYS_FILE"]
        except KeyError:
            raise ValueError("Set EC_MCP_URL and EC_MCP_KEYS_FILE.") from None
        session = os.getenv("EC_MCP_SESSION_FILE")
        return cls(
            origin,
            Path(keys).expanduser(),
            Path(session).expanduser() if session else None,
            os.getenv("EC_MCP_ENABLE_JEV") == "true",
        )

    def keys(self) -> dict[UUID, str]:
        try:
            obj = json.loads(_read(self.keys_file))
            if not isinstance(obj, dict) or not 1 <= len(obj) <= 32:
                raise ValueError
            keys = {UUID(k): v for k, v in obj.items()}
            if not all(
                isinstance(v, str) and re.fullmatch(r"ec_[A-Za-z0-9_-]{43}", v)
                for v in keys.values()
            ):
                raise ValueError
            return keys
        except TypeError, ValueError, RecursionError:
            raise ToolError(
                "Expected a JSON object mapping connection UUIDs to read-only keys."
            ) from None

    def session(self) -> str:
        if self.session_file:
            token = _read(self.session_file)
            if re.fullmatch(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", token):
                return token
        raise ToolError("Supply a valid owner session file.")


class Connection(BaseModel):
    id: UUID
    name: str
    driver: str


@dataclass
class Client:
    config: Config
    http: httpx.AsyncClient
    keys: dict[UUID, str] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.keys = self.config.keys()

    async def request(
        self,
        path: str,
        token: str,
        *,
        body: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
    ) -> Any:
        try:
            async with self.http.stream(
                "GET" if body is None else "POST",
                path,
                params=params,
                json=body,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept-Encoding": "identity",
                },
            ) as response:
                if not response.is_success:
                    message = {
                        401: "Credential expired or revoked.",
                        403: "Permission denied.",
                        404: "Resource not found.",
                        409: "Check the latest failure or wait before retrying triage.",
                        503: "Service unavailable or disabled.",
                    }.get(
                        response.status_code,
                        "Request rejected. Check the operation and inputs.",
                    )
                    raise ToolError(message)
                if response.headers.get("content-encoding", "identity") != "identity":
                    raise ToolError("Unexpected response encoding.")
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(data) + len(chunk) > MAX_BYTES:
                        raise ToolError("Result exceeds 512 KiB. Narrow the request.")
                    data.extend(chunk)
                return json.loads(data)
        except httpx.HTTPError, ValueError, RecursionError:
            raise ToolError("Cannot read the Evil Connectors API response.") from None

    async def connection(self, cid: UUID) -> Connection:
        if cid not in self.keys:
            raise ToolError("Connection is outside the configured scope.")
        data = await self.request(f"connectors/{cid}", self.keys[cid])
        if (
            data.get("id") != str(cid)
            or data.get("can_write") is not False
            or data.get("can_manage") is not False
        ):
            raise ToolError("Use a matching read-only connector key.")
        return Connection.model_validate(data)

    async def source(
        self,
        cid: UUID,
        path: str,
        *,
        body: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
    ) -> Any:
        await self.connection(cid)
        return await self.request(
            f"connectors/{cid}/{path}", self.keys[cid], body=body, params=params
        )
