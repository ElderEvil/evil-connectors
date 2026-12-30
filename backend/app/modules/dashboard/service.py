import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from evillab_kit import AccessDenied, NotFound
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.core.crypto import decrypt_secret, encrypt_secret
from app.modules.connectors.service import ConnectorService
from app.modules.dashboard.models import QueryRun, SavedQuery
from app.modules.dashboard.repository import DashboardRepository
from app.modules.dashboard.schemas import (
    ActivityDay,
    Bookmark,
    ConnectionSummary,
    Dashboard,
    RunSummary,
    SaveRequest,
)

logger = logging.getLogger(__name__)


@dataclass
class DashboardService:
    connectors: ConnectorService

    @property
    def repo(self) -> DashboardRepository:
        return DashboardRepository(
            self.connectors.repository.session, self.connectors.principal
        )

    def require_session(self) -> None:
        if self.connectors.principal.key_connector_id is not None:
            raise AccessDenied("Sign in to use the dashboard")

    def overview(self) -> Dashboard:
        self.require_session()
        repo = self.repo
        start = datetime.now(UTC).replace(
            hour=0, minute=0, second=0, microsecond=0
        ) - timedelta(days=6)
        days = [ActivityDay(day=start.date() + timedelta(days=i)) for i in range(7)]
        for day, success, count in repo.activity(start):
            index = (day - start.date()).days
            if 0 <= index < 7:
                if success:
                    days[index].succeeded = count
                else:
                    days[index].failed = count
        runs = []
        for run in repo.history(start):
            snippet = None
            if run.snippet_encrypted:
                try:
                    snippet = decrypt_secret(run.snippet_encrypted)
                except ValueError:
                    snippet = "Snippet unavailable"
            runs.append(
                RunSummary(
                    id=run.id,
                    connector_id=run.connector_id,
                    ran_at=run.ran_at,
                    snippet=snippet,
                    write=run.write,
                    success=run.success,
                    rows=run.rows,
                    duration_ms=run.duration_ms,
                )
            )
        connections = [
            ConnectionSummary(
                id=source.id,
                name=source.name,
                driver=source.driver,
                shared=grant is not None,
                pinned=bool(usage and usage.pinned),
                last_used=usage.last_used if usage else None,
                bucket_count=usage.bucket_count
                if usage
                and usage.listed_at
                and (not source.updated_at or source.updated_at <= usage.listed_at)
                else None,
            )
            for source, usage, grant in repo.connections()
        ]
        return Dashboard(
            connections=connections,
            runs=runs,
            activity=days,
            saved=[
                Bookmark(id=qid, connector_id=cid, name=name, folder=folder)
                for qid, cid, name, folder in repo.saved()
            ],
            assistant_enabled=settings.AI_ENABLED,
        )

    def update(self, cid: UUID, *, pinned: bool | None = None) -> None:
        self.require_session()
        self.connectors.read_connector(cid)
        repo = self.repo
        if pinned is None:
            repo.update_usage(cid, last_used=datetime.now(UTC))
        else:
            repo.update_usage(cid, pinned=pinned)
        repo.session.commit()

    def remember_buckets(self, cid: UUID, count: int) -> None:
        if self.connectors.principal.key_connector_id is not None:
            return
        repo = self.repo
        try:
            repo.update_usage(cid, bucket_count=count, listed_at=datetime.now(UTC))
            repo.session.commit()
        except SQLAlchemyError:
            repo.session.rollback()
            logger.warning("Could not cache bucket count")

    def record(
        self,
        cid: UUID,
        sql: str,
        *,
        write: bool,
        success: bool,
        rows: int | None,
        duration_ms: float,
    ) -> None:
        # A failed history insert must never turn a committed source write into a retry.
        repo = self.repo
        now = datetime.now(UTC)
        try:
            snippet = (
                None
                if repo.actor.key_connector_id
                else encrypt_secret(sql.strip()[:160])
            )
            repo.record(
                QueryRun(
                    user_id=repo.actor.user_id,
                    connector_id=cid,
                    ran_at=now,
                    snippet_encrypted=snippet,
                    write=write,
                    success=success,
                    rows=rows,
                    duration_ms=duration_ms,
                ),
                now - timedelta(days=7),
            )
            repo.session.commit()
        except SQLAlchemyError:
            repo.session.rollback()
            logger.warning("Could not record query history")

    def clear(self) -> None:
        self.require_session()
        repo = self.repo
        repo.clear()
        repo.session.commit()

    def save(self, cid: UUID, body: SaveRequest) -> Bookmark:
        self.require_session()
        self.connectors.read_connector(cid)
        repo = self.repo
        item = SavedQuery(
            user_id=repo.actor.user_id,
            connector_id=cid,
            name=body.name.strip(),
            folder=(body.folder or "").strip() or None,
            sql_encrypted=encrypt_secret(body.sql),
        )
        repo.save(item)
        repo.session.commit()
        return Bookmark.model_validate(item, from_attributes=True)

    def find(self, query_id: UUID) -> SavedQuery:
        self.require_session()
        item = self.repo.find(query_id)
        if item is None:
            raise NotFound("Saved query not found")
        return item

    def load(self, query_id: UUID, cid: UUID) -> SaveRequest:
        item = self.find(query_id)
        if item.connector_id != cid:
            raise NotFound("Saved query not found")
        return SaveRequest(
            name=item.name, folder=item.folder, sql=decrypt_secret(item.sql_encrypted)
        )

    def remove(self, query_id: UUID) -> None:
        repo = self.repo
        repo.remove(self.find(query_id))
        repo.session.commit()

    def edit(self, query_id: UUID, body: SaveRequest) -> Bookmark:
        item = self.find(query_id)
        item.name = body.name.strip()
        item.folder = (body.folder or "").strip() or None
        item.sql_encrypted = encrypt_secret(body.sql)
        repo = self.repo
        repo.save(item)
        repo.session.commit()
        return Bookmark.model_validate(item, from_attributes=True)
