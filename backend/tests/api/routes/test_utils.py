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


def test_ready_and_liveness(client, monkeypatch, tmp_path):
    root = tmp_path / "volume"
    monkeypatch.setattr(settings, "CONNECTOR_FILE_ROOT", root)
    assert client.get("/ready").status_code == 200
    assert list(root.iterdir()) == []
    root.rmdir()
    root.touch()
    response = client.get("/ready")
    assert response.status_code == 503 and str(root) not in response.text
    assert client.get("/health").status_code == 200


def test_closed_registration(client, monkeypatch):
    monkeypatch.setattr(settings, "PUBLIC_SIGNUP", False)
    assert client.get(settings.API_V1_STR + "/utils/public-signup/").json() is False
    response = client.post(
        settings.API_V1_STR + "/users/signup",
        json={"email": "disabled@example.com", "password": "testing-registration"},
    )
    assert response.status_code == 403
