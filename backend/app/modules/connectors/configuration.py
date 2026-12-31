"""Normalize connection settings and protect credentials across create, test and edit."""

import re
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from app.core.crypto import decrypt_secret
from app.modules.connectors.adapters import DRIVERS, AdapterError, ConnectionConfig
from app.modules.connectors.errors import InvalidConnection
from app.modules.connectors.files import database_path, file_name
from app.modules.connectors.models import Connector, ConnectorDriver
from app.modules.connectors.schemas import (
    ConnectorCreate,
    ConnectorTest,
    ConnectorUpdate,
)


def _normalize_connection(
    driver: ConnectorDriver,
    *,
    host: str | None,
    port: int | None,
    database: str | None,
    username: str | None,
    sslmode: str | None,
    path: str | None,
    endpoint: str | None,
    region: str | None,
    access_key_id: str | None,
) -> dict[str, Any]:
    driver = ConnectorDriver(driver)
    spec = DRIVERS[driver]
    if spec.form == "linux_health":
        url = (endpoint or "").strip()
        match = re.fullmatch(
            r"https://[a-zA-Z0-9][a-zA-Z0-9.-]*(?::([0-9]{1,5}))?/linux-health[.]json",
            url,
        )
        if not match or (match[1] and not 1 <= int(match[1]) <= 65535):
            raise InvalidConnection("Enter an HTTPS URL ending in /linux-health.json.")
        return {key: url if key == "endpoint" else None for key in SETTINGS}
    if spec.form == "kubernetes":
        url = (endpoint or "").strip()
        label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
        match = re.fullmatch(
            rf"https://[A-Za-z0-9.-]+(?::([0-9]{{1,5}}))?/api/v1/namespaces/{label}/configmaps/{label}(?:[.]{label})*",
            url,
        )
        if not match or (match[1] and not 1 <= int(match[1]) <= 65535):
            raise InvalidConnection("Enter an HTTPS URL for one namespaced ConfigMap.")
        return {key: url if key == "endpoint" else None for key in SETTINGS}
    if spec.form == "kafka":
        brokers = [item.strip() for item in (endpoint or "").split(",")]
        for broker in brokers:
            match = re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*:([0-9]{1,5})", broker)
            if not match or not 1 <= int(match[1]) <= 65535:
                raise InvalidConnection(
                    "Enter comma-separated host:port pairs without credentials"
                )
        mode = sslmode or "verify-full"
        if mode not in {
            "disable",
            "verify-full",
            "PLAIN",
            "SCRAM-SHA-256",
            "SCRAM-SHA-512",
        }:
            raise InvalidConnection("Unsupported Kafka security mode")
        return {
            "endpoint": ",".join(brokers),
            "sslmode": mode,
            "username": (username or "").strip() or None,
            "database": None,
            "region": None,
            "access_key_id": None,
            "path": None,
            "host": None,
            "port": None,
        }
    if spec.form == "mongodb":
        url = (endpoint or "").strip()
        # Never accept credentials or arbitrary client options in this public field.
        match = re.fullmatch(
            r"(mongodb(?:\+srv)?)://([A-Za-z0-9.-]+)(?::([0-9]{1,5}))?/([A-Za-z0-9_-]{1,63})"
            r"(?:\?((?:authSource=[A-Za-z0-9_-]{1,63}|tls=true)(?:&(?:authSource=[A-Za-z0-9_-]{1,63}|tls=true))?))?",
            url,
        )
        if (
            not match
            or (
                match[3]
                and (match[1] == "mongodb+srv" or not 1 <= int(match[3]) <= 65535)
            )
            or (
                match[5]
                and (match[5].count("authSource=") > 1 or match[5].count("tls=") > 1)
            )
        ):
            raise InvalidConnection(
                "Use mongodb://host:port/database or mongodb+srv://host/database. Enter credentials separately. Only authSource and tls=true options are supported."
            )
        return {
            "endpoint": url,
            "database": match[4],
            "username": (username or "").strip() or None,
            "region": None,
            "access_key_id": None,
            "path": None,
            "host": None,
            "port": None,
            "sslmode": None,
        }
    if spec.form == "turso":
        url = (endpoint or "").strip().removesuffix("/")
        try:
            parsed = urlsplit(url)
            valid = (
                parsed.hostname
                and parsed.port != 0
                and re.fullmatch(r"[a-zA-Z0-9.-]+(?::[0-9]+)?", parsed.netloc)
                and not re.search(r"[\\\s?#]", url)
                and not parsed.path
                and (
                    parsed.scheme in {"https", "libsql"}
                    or (
                        parsed.scheme == "http"
                        and parsed.hostname in {"localhost", "127.0.0.1"}
                    )
                )
            )
        except ValueError:
            valid = False
        if not valid:
            raise InvalidConnection(
                "Use a libsql:// or HTTPS database URL without credentials, paths or query parameters. HTTP is only allowed on loopback."
            )
        return {
            "endpoint": url,
            "region": None,
            "access_key_id": None,
            "path": None,
            "host": None,
            "port": None,
            "database": None,
            "username": None,
            "sslmode": None,
        }
    if spec.form == "storage":
        url = (endpoint or "").strip().rstrip("/")
        try:
            parsed = urlsplit(url)
            valid = (
                parsed.scheme in {"http", "https"}
                and parsed.hostname
                and parsed.username is None
                and not parsed.path
                and not parsed.query
                and not parsed.fragment
                and parsed.port != 0
                and not re.search(r"[\\\s?#]", url)
            )
        except ValueError:
            valid = False
        if not valid:
            raise InvalidConnection(
                "Use an HTTP or HTTPS endpoint without credentials, path or query"
            )
        area = (region or "us-east-1").strip()
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,63}", area):
            raise InvalidConnection("Invalid storage region")
        access = (access_key_id or "").strip()
        if not access or re.search(r"[\s/]", access):
            raise InvalidConnection("Enter an access key ID")
        return {
            "endpoint": url,
            "region": area,
            "access_key_id": access,
            "path": None,
            "host": None,
            "port": None,
            "database": None,
            "username": None,
            "sslmode": None,
        }
    no_storage = {"endpoint": None, "region": None, "access_key_id": None}
    if spec.port is not None:
        default_port = (
            spec.tls_port if sslmode == "verify-full" and spec.tls_port else spec.port
        )
        if driver != ConnectorDriver.POSTGRES and sslmode not in (
            None,
            "",
            "verify-full",
            "disable",
        ):
            raise InvalidConnection("Choose verify-full or disable for TLS")
        host_value = (host or "").strip()
        database_value = (database or "").strip()
        username_value = (username or "").strip()
        if not host_value:
            raise InvalidConnection(
                "Host is required for this server",
            )
        if driver == ConnectorDriver.REDIS:
            database_value = database_value or "0"
            if (
                not re.fullmatch(r"[0-9]{1,10}", database_value)
                or int(database_value) > 2147483647
            ):
                raise InvalidConnection("Enter a non-negative Redis database index")
            database_value = str(int(database_value))
        if not database_value:
            raise InvalidConnection(
                "Database is required for this server",
            )
        if not username_value and driver != ConnectorDriver.REDIS:
            raise InvalidConnection(
                "Username is required for this server",
            )
        return {
            **no_storage,
            "host": host_value,
            "port": port or default_port,
            "database": database_value,
            "username": username_value or None,
            "sslmode": (sslmode or "").strip() or None,
            "path": None,
        }

    path_value = file_name(path)
    return {
        **no_storage,
        "host": None,
        "port": None,
        "database": None,
        "username": None,
        "sslmode": None,
        "path": path_value,
    }


SETTINGS = (
    "host",
    "port",
    "database",
    "username",
    "sslmode",
    "path",
    "endpoint",
    "region",
    "access_key_id",
)


def prepare_connection(
    body: ConnectorCreate | ConnectorTest | ConnectorUpdate,
    existing: Connector | None = None,
) -> tuple[ConnectorDriver, dict[str, Any]]:
    """Only PATCH-like edits merge omitted settings. Tests supply a complete configuration."""
    update = isinstance(body, ConnectorUpdate)
    driver = ConnectorDriver(
        body.driver or (existing.driver if existing else ConnectorDriver.POSTGRES)
    )
    spec = DRIVERS[driver]
    if (
        existing
        and existing.driver != driver
        and (spec.fixed_driver or DRIVERS[existing.driver].fixed_driver)
    ):
        raise InvalidConnection("Create a separate connection for this driver")
    values = {key: getattr(body, key) for key in SETTINGS}
    if update and existing:
        for key in SETTINGS:
            if key not in body.model_fields_set:
                values[key] = getattr(existing, key)
    normalized = _normalize_connection(driver, **values)
    # Blank test credentials reuse the saved credential. Explicit null on edit clears it.
    supplied = "password" in body.model_fields_set if update else bool(body.password)
    reuse = existing is not None and bool(existing.password_encrypted) and not supplied
    if existing and reuse:
        if (
            existing.driver != driver
            or existing.host != normalized["host"]
            or existing.port != normalized["port"]
        ):
            raise InvalidConnection("Re-enter the password when changing servers")
        if existing.endpoint != normalized["endpoint"]:
            raise InvalidConnection("Re-enter the secret key when changing endpoints")
    if spec.form == "kafka":
        if (
            reuse
            and existing
            and (
                existing.username != normalized["username"]
                or existing.sslmode != normalized["sslmode"]
            )
        ):
            raise InvalidConnection(
                "Re-enter the password when changing Kafka authentication"
            )
        sasl = normalized["sslmode"] not in {"disable", "verify-full"}
        if bool(normalized["username"]) != sasl or bool(reuse or body.password) != sasl:
            raise InvalidConnection(
                "Use a username and password only with SASL over TLS"
            )
    if spec.form == "mongodb":
        if reuse and existing and existing.username != normalized["username"]:
            raise InvalidConnection("Re-enter the MongoDB password when changing users")
        if bool(normalized["username"]) != bool(reuse or body.password):
            raise InvalidConnection(
                "Provide both a MongoDB username and password, or leave both blank"
            )
    if spec.form != "kubernetes" and len(body.password or "") > 512:
        raise InvalidConnection("Password must be at most 512 characters.")
    if not reuse:
        if spec.form == "linux_health" and not re.fullmatch(
            r"[A-Za-z0-9._~+/=-]+", body.password or ""
        ):
            raise InvalidConnection("Enter a Linux health source bearer token.")
        if spec.form == "kubernetes" and not re.fullmatch(
            r"[A-Za-z0-9._~+/=-]+", body.password or ""
        ):
            raise InvalidConnection(
                "Enter a Kubernetes bearer token for this ConfigMap."
            )
        if spec.form == "storage" and not body.password:
            raise InvalidConnection("Secret key is required")
        if spec.form == "turso" and not re.fullmatch(r"[!-~]+", body.password or ""):
            raise InvalidConnection(
                "Enter the database auth token for this Turso endpoint"
            )
    return driver, normalized


def saved_password(connector: Connector) -> str | None:
    if not connector.password_encrypted:
        return None
    try:
        return decrypt_secret(connector.password_encrypted)
    except ValueError as exc:
        raise AdapterError(str(exc)) from exc


def resolve_config(
    owner_id: UUID, fields: dict[str, Any], password: str | None
) -> ConnectionConfig:
    settings = fields.copy()
    if settings["path"]:
        settings["path"] = database_path(owner_id, settings["path"])
    return ConnectionConfig(**settings, password=password or None)


def saved_config(connector: Connector) -> ConnectionConfig:
    fields = {key: getattr(connector, key) for key in SETTINGS}
    if DRIVERS[connector.driver].form != "file":
        fields["path"] = None
    return resolve_config(connector.owner_id, fields, saved_password(connector))
