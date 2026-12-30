"""Redis key operations. Keep binary identifiers separate from display strings."""

from base64 import urlsafe_b64encode
from collections.abc import Generator
from contextlib import contextmanager
from time import monotonic
from typing import Any

from evillab_kit import NotFound
from redis import Redis, RedisError
from redis.backoff import NoBackoff
from redis.retry import Retry

from app.modules.connectors.adapters.base import AdapterError, ConnectionConfig
from app.modules.connectors.schemas import ConnectionTestResult
from app.modules.keyvalue.schemas import KeyInfo, KeyPage, KeyPreview

LIMIT = 32
CELL_BYTES = 1024


def display(value: bytes) -> tuple[str, bool]:
    try:
        text = value.decode()
        if "\0" not in text:
            return text, False
    except UnicodeDecodeError:
        pass
    return "base64:" + urlsafe_b64encode(value).decode(), True


def info(key: bytes | str, kind: bytes | str, ttl: int) -> KeyInfo:
    if isinstance(key, str):
        key = key.encode()
    if isinstance(kind, str):
        kind = kind.encode()
    if kind == b"none" or ttl == -2:
        raise NotFound("Key expired or no longer exists")
    name, binary = display(key)
    return KeyInfo(
        key=urlsafe_b64encode(key).decode(),
        name=name,
        binary=binary,
        kind=kind.decode(),
        ttl_ms=None if ttl == -1 else ttl,
    )


class RedisAdapter:
    def __init__(self, config: ConnectionConfig):
        self.config = config

    @contextmanager
    def _client(self) -> Generator[Redis]:
        c = self.config
        try:
            with Redis(
                host=c.host or "",
                port=c.port or 6379,
                db=int(c.database or 0),
                username=c.username or None,
                password=c.password or None,
                ssl=c.sslmode == "verify-full",
                ssl_check_hostname=True,
                ssl_cert_reqs="required",
                socket_connect_timeout=5,
                socket_timeout=5,
                retry=Retry(NoBackoff(), 0),
                protocol=2,
            ) as client:
                yield client
        except (RedisError, OSError, ValueError) as exc:
            raise AdapterError(
                "Redis request failed. Check the connection, database index and command permissions."
            ) from exc

    def test_connection(self) -> ConnectionTestResult:
        start = monotonic()
        try:
            with self._client() as client:
                client.ping()
            return ConnectionTestResult(
                ok=True,
                message="Connected",
                latency_ms=round((monotonic() - start) * 1000, 2),
            )
        except AdapterError as exc:
            return ConnectionTestResult(ok=False, message=str(exc))

    def scan(self, pattern: str, cursor: int) -> KeyPage:
        with self._client() as client:
            next_cursor, names = client.scan(cursor=cursor, match=pattern, count=80)
            names = list(dict.fromkeys(names))
            if len(names) > 512 or any(len(k) > 6144 for k in names):
                raise AdapterError("Scan page too large. Narrow the key pattern.")
            with client.pipeline(transaction=False) as pipe:
                for key in names:
                    pipe.type(key)
                    pipe.pttl(key)
                meta = pipe.execute()
            keys = [
                info(key, kind, ttl)
                for key, kind, ttl in zip(names, meta[::2], meta[1::2], strict=True)
                if kind != b"none" and ttl != -2
            ]
            return KeyPage(keys=keys, cursor=str(next_cursor) if next_cursor else None)

    def expire(self, key: bytes, seconds: int | None) -> KeyInfo:
        with self._client() as client:
            if seconds is None:
                client.persist(key)
            elif not client.expire(key, seconds):
                raise NotFound("Key expired or no longer exists")
            return info(key, client.type(key), client.pttl(key))

    def preview(self, key: bytes) -> KeyPreview:
        with self._client() as client:
            metadata = info(key, client.type(key), client.pttl(key))
            columns = ["Value"]
            rows: list[list[Any]] = []
            more = False
            match metadata.kind:
                case "string":
                    rows = [[client.getrange(key, 0, CELL_BYTES)]]
                case "hash":
                    columns = ["Field", "Value"]
                    cursor, fields = client.hscan(key, count=LIMIT)
                    if not isinstance(fields, dict):
                        raise AdapterError("Invalid hash response")
                    more = bool(cursor)
                    rows = [[k, v] for k, v in fields.items()]
                case "set":
                    cursor, members = client.sscan(key, count=LIMIT)
                    more = bool(cursor)
                    rows = [[v] for v in members]
                case "list":
                    columns = ["Index", "Value"]
                    rows = [[i, v] for i, v in enumerate(client.lrange(key, 0, LIMIT))]
                case "zset":
                    columns = ["Member", "Score"]
                    rows = [
                        [v, score]
                        for v, score in client.zrange(key, 0, LIMIT, withscores=True)
                    ]
                case "stream":
                    columns = ["Entry", "Field", "Value"]
                    for entry, fields in client.xrange(key, count=LIMIT + 1) or []:
                        if not fields:
                            continue
                        rows.extend([entry, k, v] for k, v in fields.items())
                        if len(rows) > LIMIT:
                            break
                case _:
                    raise AdapterError("Preview unavailable for this Redis type")
            if not client.exists(key):
                raise NotFound("Key expired or no longer exists")

        def cell(value: Any) -> str:
            nonlocal more
            if not isinstance(value, bytes):
                return str(value)
            more = more or len(value) > CELL_BYTES
            return display(value[:CELL_BYTES])[0]

        values = [[cell(v) for v in row] for row in rows[:LIMIT]]
        return KeyPreview(
            **metadata.model_dump(),
            columns=columns,
            rows=values,
            truncated=more or len(rows) > LIMIT,
        )
