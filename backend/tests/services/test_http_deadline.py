from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from time import monotonic, sleep

import pytest

from app.modules.connectors.adapters import (
    AdapterError,
    ConnectionConfig,
    clickhouse,
    kubernetes,
    turso,
)


class Trickle(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.rfile.read(int(self.headers.get("Content-Length", "0")))
        self.send_response(200)
        self.end_headers()
        try:
            for _ in range(24):
                self.wfile.write(b" ")
                sleep(0.05)
        except OSError:
            pass  # Reader stopped at the deadline.

    do_POST = do_GET


@pytest.mark.parametrize(
    ("source", "message"),
    [
        (kubernetes, "Kubernetes report source is unavailable"),
        (turso, "Turso request failed"),
        (clickhouse, "ClickHouse request failed"),
    ],
)
def test_source_deadline(source, message, monkeypatch):
    monkeypatch.setattr(source, "FETCH_TIMEOUT", 0.35)
    with HTTPServer(("127.0.0.1", 0), Trickle) as server:
        server.timeout = 2
        worker = Thread(target=server.handle_request, daemon=True)
        worker.start()
        config = ConnectionConfig(
            host="127.0.0.1",
            port=server.server_port,
            password="fixture",
            endpoint=f"http://127.0.0.1:{server.server_port}",
        )
        start = monotonic()
        with pytest.raises(AdapterError, match=message):
            if source is kubernetes:
                kubernetes.KubernetesAdapter(config).report()
            elif source is turso:
                turso.TursoAdapter(config).execute_query("SELECT 1", max_rows=1)
            else:
                clickhouse.ClickHouseAdapter(config).run("SELECT 1", 1)
        assert 0.30 <= monotonic() - start < 1
        worker.join(timeout=2)
