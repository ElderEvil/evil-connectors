from fastapi.testclient import TestClient

from app.core.config import settings


def test_health_check_has_request_id_header(client: TestClient) -> None:
    response = client.get(f"{settings.API_V1_STR}/utils/health-check/")
    assert response.status_code == 200
    assert response.json() is True
    assert response.headers.get("x-request-id")


def test_request_id_header_is_adopted(client: TestClient) -> None:
    response = client.get(
        f"{settings.API_V1_STR}/utils/health-check/",
        headers={"X-Request-ID": "test-correlation-id"},
    )
    assert response.headers.get("x-request-id") == "test-correlation-id"


def test_root_health_check(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() is True
