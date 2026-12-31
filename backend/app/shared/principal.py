from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Principal:
    user_id: UUID
    is_superuser: bool = False
    key_connector_id: UUID | None = None
    key_can_write: bool = False
    key_id: UUID | None = None
