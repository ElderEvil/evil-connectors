from tempfile import TemporaryFile

from fastapi import APIRouter, Depends, HTTPException
from pydantic.networks import EmailStr
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import text

from app.api.deps import SessionDep, get_current_active_superuser
from app.core.config import settings
from app.models import Message
from app.utils import generate_test_email, send_email

router = APIRouter(prefix="/utils", tags=["utils"])


@router.post(
    "/test-email/",
    dependencies=[Depends(get_current_active_superuser)],
    status_code=201,
)
def test_email(email_to: EmailStr) -> Message:
    """
    Test emails.
    """
    email_data = generate_test_email(email_to=email_to)
    send_email(
        email_to=email_to,
        subject=email_data.subject,
        html_content=email_data.html_content,
    )
    return Message(message="Test email sent")


@router.get("/health-check/")
async def health_check() -> bool:
    return True


def readiness_check(session: SessionDep) -> bool:
    """Check local dependencies without probing any source connectors."""
    try:
        session.connection().execute(text("SELECT 1 FROM connector LIMIT 0"))
        settings.CONNECTOR_FILE_ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
        with TemporaryFile(dir=settings.CONNECTOR_FILE_ROOT) as probe:
            probe.write(b"1")
            probe.flush()
    except (SQLAlchemyError, OSError) as exc:
        raise HTTPException(
            status_code=503, detail="Application dependencies unavailable"
        ) from exc
    return True


@router.get("/public-signup/")
def public_signup_enabled() -> bool:
    return settings.PUBLIC_SIGNUP
