from secrets import token_urlsafe

from fastapi import FastAPI
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

POLICY = "default-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"


def _docs_policy(path: str, nonce: str) -> str:
    # Only FastAPI's own bootstrap scripts and CDN bundle tags get the nonce.
    policy = f"{POLICY}; script-src 'self' 'nonce-{nonce}'"
    if path == "/docs":
        # Swagger ships a separate stylesheet and embedded icons.
        return (
            policy
            + "; style-src 'self' https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui.css; img-src 'self' data:"
        )
    if path == "/redoc":
        # ReDoc 2.5.4 creates empty and populated styles before reading its nonce.
        # Its search runs in a blob worker and the UI uses icons and a logo.
        return (
            policy + f"; style-src 'self' 'nonce-{nonce}'"
            " 'sha256-47DEQpj8HBSa+/TImW+5JCeuQeRkm5NMpJWZG3hSuFU='"
            " 'sha256-QMIg+bpjm3JdElJ388KYke01izlUW0UoNOeKjpMxdgc='"
            "; worker-src blob:; img-src 'self' data: https://cdn.redoc.ly/redoc/logo-mini.svg"
        )
    return policy


def _docs_html(body: bytes, nonce: str) -> bytes:
    # FastAPI's generated docs have no nonce option. Pin the hashed ReDoc
    # bundle and avoid adding third-party font and favicon origins.
    attr = f' nonce="{nonce}"'.encode()
    body = body.replace(b"<script>", b"<script" + attr + b">").replace(
        b'<script src="https://cdn.jsdelivr.net/npm/',
        b"<script" + attr + b' src="https://cdn.jsdelivr.net/npm/',
    )
    body = body.replace(b"<style>", b"<style" + attr + b">").replace(
        b"<redoc ", b"<redoc" + attr + b" "
    )
    body = body.replace(b"/redoc@2/", b"/redoc@2.5.4/").replace(
        b"https://fastapi.tiangolo.com/img/favicon.png", b"/assets/images/favicon.png"
    )
    return b"\n".join(
        line
        for line in body.split(b"\n")
        if b"https://fonts.googleapis.com/" not in line
    )


class BrowserApp(FastAPI):
    def build_middleware_stack(self) -> ASGIApp:
        # Wrap Starlette's error middleware too, including unhandled 500s.
        stack = super().build_middleware_stack()

        async def app(scope: Scope, receive: Receive, send: Send) -> None:
            nonce = ""
            docs = False

            async def headers(message: Message) -> None:
                nonlocal nonce, docs
                if message["type"] == "http.response.start":
                    h = MutableHeaders(scope=message)
                    policy = POLICY
                    if (
                        message["status"] == 200
                        and h.get("content-type", "").startswith("text/html")
                        and "content-disposition" not in h
                    ):
                        path = scope["path"].removeprefix(scope.get("root_path", ""))
                        docs = path in (
                            self.docs_url,
                            self.redoc_url,
                            self.swagger_ui_oauth2_redirect_url,
                        )
                        if docs:
                            nonce = token_urlsafe(24)
                            policy = _docs_policy(path, nonce)
                            h["Cache-Control"] = "no-store"
                            del h["content-length"]
                        else:
                            # CodeMirror injects a stylesheet on first use. Keep the
                            # fixed-size placeholder and nonce the same byte length.
                            nonce = token_urlsafe(24)
                            policy += f"; style-src 'self' 'nonce-{nonce}'"
                            h["Cache-Control"] = "no-store"
                            del h["etag"]
                            del h["last-modified"]
                    h.setdefault("Content-Security-Policy", policy)
                    h.setdefault("X-Frame-Options", "DENY")
                    h.setdefault("X-Content-Type-Options", "nosniff")
                    h.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
                    h.setdefault(
                        "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
                    )
                elif nonce and message["type"] == "http.response.body":
                    if docs:
                        message["body"] = _docs_html(message["body"], nonce)
                    else:
                        message["body"] = message["body"].replace(
                            b"__EDITOR_STYLE_NONCE_32_BYTES___", nonce.encode(), 1
                        )
                await send(message)

            await stack(scope, receive, headers)

        return app
