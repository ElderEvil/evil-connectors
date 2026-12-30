from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col, delete, func, select

from app.modules.connectors.models import Connector
from app.modules.connectors.repository import ConnectorRepository
from app.modules.dashboard.models import ConnectionUsage, QueryRun, SavedQuery
from app.modules.permissions.models import ConnectorGrant
from app.shared.principal import Principal


@dataclass
class DashboardRepository:
    session: Session
    actor: Principal

    @property
    def visibility(self) -> list[Any]:
        return ConnectorRepository.visible_filters(
            None if self.actor.is_superuser else self.actor.user_id
        )

    def connections(self):
        uid = self.actor.user_id
        return self.session.exec(
            select(
                Connector,
                ConnectionUsage,
                ConnectorGrant.user_id,
            )
            .select_from(Connector)
            .outerjoin(
                ConnectionUsage,
                (col(ConnectionUsage.connector_id) == Connector.id)
                & (col(ConnectionUsage.user_id) == uid),
            )
            .outerjoin(
                ConnectorGrant,
                (col(ConnectorGrant.connector_id) == Connector.id)
                & (col(ConnectorGrant.user_id) == uid),
            )
            .where(*self.visibility)
            .order_by(
                col(ConnectionUsage.last_used).desc().nullslast(),
                col(Connector.created_at).desc(),
            )
        ).all()

    def update_usage(self, cid: UUID, **changes: Any) -> None:
        stmt = insert(ConnectionUsage).values(
            user_id=self.actor.user_id, connector_id=cid, **changes
        )
        self.session.exec(
            stmt.on_conflict_do_update(
                index_elements=["user_id", "connector_id"], set_=changes
            )
        )

    def record(self, run: QueryRun, cutoff: datetime) -> None:
        self.session.add(run)
        self.update_usage(run.connector_id, last_used=run.ran_at)
        self.session.exec(
            delete(QueryRun).where(
                col(QueryRun.user_id) == self.actor.user_id,
                col(QueryRun.ran_at) < cutoff,
            )
        )

    def clear(self) -> None:
        self.session.exec(
            delete(QueryRun).where(col(QueryRun.user_id) == self.actor.user_id)
        )

    def history(self, since: datetime):
        return self.session.exec(
            select(QueryRun)
            .join(Connector)
            .where(
                col(QueryRun.user_id) == self.actor.user_id,
                QueryRun.ran_at >= since,
                *self.visibility,
            )
            .order_by(col(QueryRun.ran_at).desc())
            .limit(50)
        ).all()

    def activity(self, since: datetime):
        day = func.date(func.timezone("UTC", QueryRun.ran_at))
        return self.session.exec(
            select(day, QueryRun.success, func.count())
            .select_from(QueryRun)
            .join(Connector)
            .where(
                col(QueryRun.user_id) == self.actor.user_id,
                QueryRun.ran_at >= since,
                *self.visibility,
            )
            .group_by(day, col(QueryRun.success))
        ).all()

    def saved(self):
        return self.session.exec(
            select(
                SavedQuery.id,
                SavedQuery.connector_id,
                SavedQuery.name,
                SavedQuery.folder,
            )
            .join(Connector)
            .where(SavedQuery.user_id == self.actor.user_id, *self.visibility)
            .order_by(col(SavedQuery.id).desc())
        ).all()

    def find(self, query_id: UUID) -> SavedQuery | None:
        return self.session.exec(
            select(SavedQuery)
            .join(Connector)
            .where(
                SavedQuery.id == query_id,
                SavedQuery.user_id == self.actor.user_id,
                *self.visibility,
            )
        ).first()

    def save(self, item: SavedQuery) -> None:
        self.session.add(item)

    def remove(self, item: SavedQuery) -> None:
        self.session.delete(item)
