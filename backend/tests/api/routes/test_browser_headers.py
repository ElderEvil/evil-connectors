import re
from pathlib import Path

from fastapi.testclient import TestClient
from httpx import Response

from app.core.browser import BrowserApp


def check(response: Response, status: int) -> str:
    assert response.status_code == status
    for name, value in {
        "X-Frame-Options": "DENY",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    }.items():
        assert response.headers.get_list(name) == [value]
    (policy,) = response.headers.get_list("Content-Security-Policy")
    assert policy.startswith(
        "default-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
    )
    assert "unsafe-" not in policy
    return policy


def test_frontend_and_errors(tmp_path: Path) -> None:
    app = BrowserApp()

    @app.get("/broken")
    def broken() -> None:
        raise RuntimeError("broken")

    (tmp_path / "index.html").write_text(
        '<meta name="editor-style" nonce="__EDITOR_STYLE_NONCE_32_BYTES___">'
    )
    (tmp_path / "asset.js").write_text("void 0")
    app.frontend("/", directory=tmp_path)
    with TestClient(app, raise_server_exceptions=False) as client:
        base = check(client.get("/asset.js"), 200)
        assert check(client.get("/broken"), 500) == base
        page = client.get("/")
        policy = check(page, 200)
        nonce = re.search(r'nonce="([^"]+)"', page.text)
        assert nonce and policy == f"{base}; style-src 'self' 'nonce-{nonce[1]}'"
        assert int(page.headers["content-length"]) == len(page.content)
        assert page.headers["cache-control"] == "no-store"
        assert check(client.get("/"), 200) != policy


def test_api_and_documentation(client: TestClient) -> None:
    base = check(client.get("/health"), 200)
    assert check(client.get("/api/v1/users/me"), 401) == base
    for path in ("/docs", "/redoc", "/docs/oauth2-redirect"):
        response = client.get(path)
        policy = check(response, 200)
        scripts = re.findall(r"<script([^>]*)>", response.text)
        assert scripts
        for tag in scripts:
            nonce = re.search(r'nonce="([^"]+)"', tag)
            assert nonce and f"'nonce-{nonce[1]}'" in policy
        assert response.headers["cache-control"] == "no-store"
        if path == "/redoc":
            assert "/redoc@2.5.4/" in response.text
            assert "fonts.googleapis.com" not in response.text
