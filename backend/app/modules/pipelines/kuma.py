"""Best-effort Push heartbeats. No retries or pending jobs."""

import json
import re
from collections.abc import Sequence
from threading import Thread
from uuid import UUID, uuid4

from evillab_kit import InvalidInput
from evillab_kit.http import bounded_fetch
from pydantic import HttpUrl, SecretStr
from sqlmodel import Session

from app.core.config import settings
from app.core.crypto import decrypt_secret, encrypt_secret
from app.core.db import engine
from app.modules.pipelines.models import Pipeline
from app.modules.pipelines.repository import PipelineRepository


def encrypted_token(link: SecretStr) -> str:
    if not settings.UPTIME_KUMA_URL:
        raise InvalidInput("Kuma alerts are unavailable")
    raw = link.get_secret_value().strip()
    # Match the original path before any URL normalization could hide
    # traversal, escapes or extra segments. Discard even the query string.
    match = re.fullmatch(
        r"https?://[^/?#@\\\s]+/api/push/([A-Za-z0-9]{32})(?:\?[^#]*)?", raw
    )
    if match and raw.isprintable() and len(raw) <= 2048:
        try:
            HttpUrl(raw)
        except ValueError:
            pass
        else:
            return encrypt_secret(match[1])
    raise InvalidInput("Paste the full Uptime Kuma Push link")


def send(secret: str, name: str, outcome: str) -> bool:
    base = settings.UPTIME_KUMA_URL
    if not base:
        return False
    try:
        token = decrypt_secret(secret)
        raw = bounded_fetch(
            "GET",
            str(base).rstrip("/") + "/api/push/" + token,
            params={
                "status": "down" if outcome == "Failed" else "up",
                "msg": f"{outcome} · {name}",
            },
            timeout=2,
            max_bytes=1024,
        )
        return json.loads(raw).get("ok") is True
    except Exception:
        # Neither a transport exception nor the response body is safe to log.
        return False


def _deliver(pid: UUID, attempt: UUID, secret: str, name: str, outcome: str) -> None:
    failed = not send(secret, name, outcome)
    # A later run, replacement or removal invalidates this attempt.
    try:
        with Session(engine) as session:
            PipelineRepository(session).record_delivery(pid, attempt, failed)
            session.commit()
    except Exception:
        # The run is final. Never retry a push on a bookkeeping failure.
        return


def commit_results(session: Session, items: Sequence[Pipeline]) -> None:
    """Snapshot only primitive values before commit expires the ORM objects."""
    deliveries = []
    for item in items:
        if settings.UPTIME_KUMA_URL and item.kuma_token_encrypted:
            item.kuma_attempt = uuid4()
            outcome = "Succeeded" if item.status == "succeeded" else "Failed"
            deliveries.append(
                (
                    item.id,
                    item.kuma_attempt,
                    item.kuma_token_encrypted,
                    item.name,
                    outcome,
                )
            )
    session.commit()
    if not deliveries:
        return

    # Recovery can finish many stale runs at once. Use one thread for
    # the entire commit, without capturing the session or any ORM object.
    def deliver() -> None:
        for args in deliveries:
            _deliver(*args)

    try:
        Thread(target=deliver, daemon=True).start()
    except RuntimeError:
        # Thread exhaustion must not change the committed result.
        return
