import secrets
from datetime import timedelta
from uuid import UUID

from evillab_kit import AccessDenied, NotFound, utcnow
from sqlmodel import Session

from app.modules.audit.service import AuditService
from app.modules.connectors.repository import ConnectorRepository
from app.modules.connectors.service import ConnectorService
from app.modules.permissions.service import digest
from app.modules.tokens.models import PersonalToken
from app.modules.tokens.repository import TokenRepository
from app.modules.tokens.schemas import IssuedToken, TokenCreate, TokenPublic
from app.shared.principal import Principal

PREFIX = "ecp_"


def authenticate_personal(
    session: Session, secret: str
) -> tuple[PersonalToken, list[UUID]] | None:
    repo = TokenRepository(session)
    token = repo.active(digest(secret))
    if token is None or not (
        ids := repo.connections(token.user_id, [token.id])[token.id]
    ):
        return None
    return token, ids


class TokenService:
    def __init__(self, session: Session, uid: UUID):
        self.repo = TokenRepository(session)
        self.actor = Principal(uid)
        self.audit = AuditService(session)

    def all(self) -> list[TokenPublic]:
        tokens = self.repo.owned(self.actor.user_id)
        ids = self.repo.connections(self.actor.user_id, [token.id for token in tokens])
        return [
            TokenPublic(
                **token.model_dump(exclude={"digest", "user_id"}),
                connector_ids=ids[token.id],
            )
            for token in tokens
        ]

    def issue(self, request: TokenCreate) -> IssuedToken:
        session = self.repo.session
        service = ConnectorService(ConnectorRepository(session), self.actor)
        for cid in request.connector_ids:
            if service.read_connector(cid).owner_id != self.actor.user_id:
                raise AccessDenied("Select connections you own")
        secret = PREFIX + secrets.token_urlsafe(32)
        token = PersonalToken(
            user_id=self.actor.user_id,
            digest=digest(secret),
            expires_at=utcnow() + timedelta(days=request.days),
            **request.model_dump(exclude={"days", "connector_ids"}),
        )
        self.repo.save(token, request.connector_ids)
        for cid in request.connector_ids:
            self.audit.access(
                self.actor,
                cid,
                "token.issued",
                key_id=token.id,
                can_write=False,
                expires_at=token.expires_at,
            )
        issued = IssuedToken(
            **token.model_dump(exclude={"digest", "user_id"}),
            connector_ids=sorted(request.connector_ids),
            token=secret,
        )
        session.commit()
        return issued

    def revoke(self, tid: UUID) -> None:
        token = self.repo.lock(self.actor.user_id, tid)
        if not token:
            raise NotFound("Token not found")
        for cid in self.repo.connections(token.user_id, [token.id])[token.id]:
            self.audit.access(
                self.actor,
                cid,
                "token.revoked",
                key_id=token.id,
                previous_write=False,
                expires_at=token.expires_at,
            )
        self.repo.session.delete(token)
        self.repo.session.commit()
