import pytest


@pytest.fixture(scope="session", autouse=True)
def db() -> None:
    """Service unit tests use isolated doubles and need no application database."""
