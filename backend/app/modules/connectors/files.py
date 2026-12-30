import re
from uuid import UUID

from app.core.config import settings
from app.modules.connectors.errors import InvalidConnection


def file_name(raw: str | None) -> str:
    name = (raw or "").strip()
    if not re.fullmatch(
        r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,180}\.(?:sqlite3?|db|duckdb)", name, re.I
    ):
        raise InvalidConnection(
            "Use a database filename ending in .sqlite, .sqlite3, .db or .duckdb, without directories"
        )
    return name


def database_path(owner_id: UUID, raw: str | None) -> str:
    name = file_name(raw)
    try:
        directory = settings.CONNECTOR_FILE_ROOT.resolve() / str(owner_id)
        if directory.is_symlink():
            raise InvalidConnection("Invalid database directory")
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = directory / name
        if path.is_symlink() or (
            path.exists() and (not path.is_file() or path.stat().st_nlink != 1)
        ):
            raise InvalidConnection("Invalid database file")
        return str(path)
    except (OSError, RuntimeError) as exc:
        raise InvalidConnection("Database directory is unavailable") from exc
