from dataclasses import dataclass
from uuid import UUID

from evillab_kit import utcnow
from sqlmodel import Session, col, select

from app.models import User
from app.modules.connectors.models import Connector
from app.modules.tokens.models import PersonalToken, TokenConnection


@dataclass
class TokenRepository:
    session: Session

    def active(self, digest: str) -> PersonalToken | None:
        return self.session.exec(
            select(PersonalToken)
            .join(User)
            .where(
                PersonalToken.digest == digest,
                PersonalToken.expires_at > utcnow(),
                col(User.is_active).is_(True),
            )
        ).first()

    def owned(self, uid: UUID):
        return self.session.exec(
            select(PersonalToken)
            .where(PersonalToken.user_id == uid)
            .order_by(col(PersonalToken.id).desc())
        ).all()

    def lock(self, uid: UUID, tid: UUID):
        return self.session.exec(
            select(PersonalToken)
            .where(PersonalToken.id == tid, PersonalToken.user_id == uid)
            .with_for_update()
        ).first()

    def connections(self, uid: UUID, token_ids: list[UUID]) -> dict[UUID, list[UUID]]:
        result = {tid: list[UUID]() for tid in token_ids}
        if token_ids:
            rows = self.session.exec(
                select(TokenConnection.token_id, TokenConnection.connector_id)
                .join(Connector)
                .where(
                    col(TokenConnection.token_id).in_(token_ids),
                    Connector.owner_id == uid,
                    col(Connector.is_deleted).is_(False),
                )
                .order_by(col(TokenConnection.connector_id))
            )
            for tid, cid in rows:
                result[tid].append(cid)
        return result

    def save(self, token: PersonalToken, ids: set[UUID]) -> None:
        self.session.add(token)
        self.session.flush()
        self.session.add_all(
            [TokenConnection(token_id=token.id, connector_id=cid) for cid in ids]
        )
