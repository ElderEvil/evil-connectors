"""TypeSafe System One decisions for failed runs. No source or database access."""

import os
from typing import Literal

import httpx
from evillab_kit import utcnow
from pydantic import BaseModel, Field, ValidationError

from app.core.config import settings
from app.modules.pipelines.schemas import FailureAssessment, FailureEvidence, ReviewArea

MODEL = "jev-latest"
CRITERIA: dict[ReviewArea, str] = {
    "access": "Access validation failed. Check the current permissions and configuration.",
    "source": "The source read failed. Inspect availability, read access and input compatibility.",
    "destination": "Writing failed. Check for partial writes and destination constraints before retrying.",
    "recurring": "Repeated failures in the same phase warrant investigation across runs.",
    "review": "The evidence is inconclusive. Request human review.",
}


class JevUnavailable(Exception):
    """Never expose provider exceptions, responses or credentials."""


class Choice(BaseModel):
    type: Literal["choice"]
    choice: ReviewArea
    confidence: float = Field(strict=True, ge=0, le=1, allow_inf_nan=False)


class Answer(BaseModel):
    answers: dict[str, Choice]


def _api_key() -> str:
    if not settings.JEV_ENABLED:
        return ""
    key = os.environ.get("TYPESAFE_API_KEY", "").strip()
    path = settings.TYPESAFE_API_KEY_FILE
    if not key and path is not None:
        try:
            key = path.expanduser().read_text(encoding="ascii").strip()
        except OSError, UnicodeError, RuntimeError:
            return ""
    if not key.isascii() or not key.isprintable() or " " in key:
        return ""
    return key


def enabled() -> bool:
    return bool(_api_key())


def assess(evidence: FailureEvidence) -> FailureAssessment:
    key = _api_key()
    if not key:
        raise JevUnavailable
    body = {
        "model": MODEL,
        "state": evidence.model_dump(mode="json"),
        "questions": {
            "next_check": {
                "type": "choice",
                "instructions": "Choose the first diagnostic check for this failed data transfer. The earlier counts summarize up to five prior attempts. Optional catalog flags describe current visibility and column names only. They cannot confirm past conditions, types or privileges. Prefer review if uncertain. Never infer a specific root cause.",
                "criteria": CRITERIA,
            }
        },
    }
    try:
        response = httpx.post(
            "https://api.typesafe.ai/v1/systemone",
            headers={"Authorization": "Bearer " + key},
            json=body,
            timeout=8,
            follow_redirects=False,
            trust_env=False,
        )
        response.raise_for_status()
        answer = Answer.model_validate_json(response.content).answers["next_check"]
    except httpx.HTTPError, ValidationError, KeyError, UnicodeError:
        raise JevUnavailable from None
    # A high score cannot override contradictory run metadata.
    supported = answer.choice == evidence.phase or (
        answer.choice == "recurring"
        and evidence.same_phase_failures > 0
        and evidence.phase != "unknown"
    )
    return FailureAssessment(
        evidence=evidence,
        choice=answer.choice,
        confidence=answer.confidence,
        review_required=answer.confidence < 0.75 or not supported,
        assessed_at=utcnow(),
        model=MODEL,
        policy="pipeline-triage-v1",
    )
