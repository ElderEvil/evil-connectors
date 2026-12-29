from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from evillab_kit import Pagination
from sqlmodel import Session, col, func, select

from app.modules.connectors.models import Connector


@dataclass
class ConnectorRepository:
    session: Session

    def get(self, connector_id: UUID) -> Connector | None:
        connector = self.session.get(Connector, connector_id)
        return connector if connector and not connector.is_deleted else None

    def name_exists(
        self, owner_id: UUID, name: str, exclude_id: UUID | None = None
    ) -> bool:
        statement = select(Connector.id).where(
            Connector.owner_id == owner_id,
            col(Connector.is_deleted).is_(False),
            func.lower(Connector.name) == name.lower(),
        )
        if exclude_id is not None:
            statement = statement.where(col(Connector.id) != exclude_id)
        return self.session.exec(statement).first() is not None

    def page(
        self, owner_id: UUID | None, pagination: Pagination
    ) -> tuple[Sequence[Connector], int]:
        filters: list[Any] = [col(Connector.is_deleted).is_(False)]
        if owner_id is not None:
            filters.append(Connector.owner_id == owner_id)
        count = self.session.exec(
            select(func.count()).select_from(Connector).where(*filters)
        ).one()
        statement = (
            select(Connector)
            .where(*filters)
            .order_by(col(Connector.created_at).desc())
            .offset(pagination.skip)
            .limit(pagination.limit)
        )
        return self.session.exec(statement).all(), count

    def save(self, connector: Connector) -> None:
        self.session.add(connector)
