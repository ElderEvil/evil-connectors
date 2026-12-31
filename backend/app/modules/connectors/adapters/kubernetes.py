"""Read one Prowler CSV from a named ConfigMap without wider cluster access."""

import csv
import io
import json
import ssl
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from app.modules.connectors.adapters.base import AdapterError, ConnectionConfig
from app.modules.connectors.schemas import ConnectionTestResult

MAX_REPORT = 1024 * 1024
MAX_ENVELOPE = 6 * MAX_REPORT + 64 * 1024
SERVICE_ACCOUNT = Path("/var/run/secrets/evil-connectors/prowler")


class InvalidReport(AdapterError):
    def __init__(self) -> None:
        super().__init__("Expected a valid Prowler CSV for one Kubernetes cluster.")


class ReportTooLarge(AdapterError):
    def __init__(self) -> None:
        super().__init__("Prowler report exceeds the 1 MiB limit.")


def validate_csv(report: str) -> str:
    if len(report.encode("utf-8")) > MAX_REPORT:
        raise ReportTooLarge
    if "\x00" in report:
        raise InvalidReport
    reader = csv.reader(
        io.StringIO(report.removeprefix("\ufeff"), newline=""),
        delimiter=";",
        strict=True,
    )
    header = next(reader, [])
    required = {"PROVIDER", "ACCOUNT_UID", "CHECK_ID", "STATUS"}
    if not required.issubset(header) or len(set(header)) != len(header) or "" in header:
        raise InvalidReport
    cluster = None
    for row in reader:
        if len(row) != len(header):
            raise InvalidReport
        fields = dict(zip(header, row, strict=True))
        uid = fields["ACCOUNT_UID"]
        if (
            fields["PROVIDER"].strip().lower() != "kubernetes"
            or not uid.strip()
            or uid != uid.strip()
            or cluster not in (None, uid)
            or not fields["CHECK_ID"].strip()
            or fields["STATUS"] not in {"PASS", "FAIL", "MANUAL"}
        ):
            raise InvalidReport
        cluster = uid
    if cluster is None:
        raise InvalidReport
    return report


@dataclass
class KubernetesAdapter:
    config: ConnectionConfig
    projected: bool = False

    def report(self) -> str:
        url = self.config.endpoint
        if not url:
            raise AdapterError("Configure a ConfigMap URL.")
        token = self.config.password
        verify: bool | ssl.SSLContext = True
        try:
            if self.projected:
                if not url.startswith(
                    "https://kubernetes.default.svc/api/v1/namespaces/"
                ):
                    raise AdapterError("Unexpected Kubernetes API host.")
                token = (SERVICE_ACCOUNT / "token").read_text(encoding="ascii").strip()
                verify = ssl.create_default_context(
                    cafile=str(SERVICE_ACCOUNT / "ca.crt")
                )
            if not token:
                raise AdapterError("Configure a Kubernetes bearer token.")
            with httpx.stream(
                "GET",
                url,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/json",
                    "Accept-Encoding": "identity",
                },
                verify=verify,
                follow_redirects=False,
                trust_env=False,
                timeout=10,
            ) as response:
                if response.status_code != 200:
                    raise AdapterError(
                        "Cannot read the configured ConfigMap. Check the URL and access grant."
                    )
                if (
                    response.headers.get("content-encoding", "identity").lower()
                    != "identity"
                ):
                    raise InvalidReport
                body = bytearray()
                for block in response.iter_bytes(chunk_size=65536):
                    if len(body) + len(block) > MAX_ENVELOPE:
                        raise ReportTooLarge
                    body.extend(block)
            resource = json.loads(body.decode("utf-8"))
            metadata = resource["metadata"]
            parts = urlsplit(url).path.split("/")
            if (
                resource["kind"] != "ConfigMap"
                or resource["apiVersion"] != "v1"
                or metadata["namespace"] != parts[-3]
                or metadata["name"] != parts[-1]
            ):
                raise InvalidReport
            report = resource["data"]["prowler.csv"]
            if not isinstance(report, str):
                raise InvalidReport
            return validate_csv(report)
        except OSError, httpx.HTTPError, httpx.InvalidURL:
            raise AdapterError("The Kubernetes report source is unavailable.") from None
        except csv.Error, ValueError, KeyError, TypeError, IndexError, RecursionError:
            raise InvalidReport from None

    def test_connection(self) -> ConnectionTestResult:
        try:
            self.report()
        except AdapterError as exc:
            return ConnectionTestResult(ok=False, message=str(exc))
        return ConnectionTestResult(ok=True, message="Prowler report available.")
