import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlmodel import Session, select

from app.models import User
from app.modules.audit.service import AuditService
from app.modules.connectors.errors import ConnectorNotFound, InvalidConnection
from app.modules.connectors.models import Connector
from app.modules.permissions.models import ConnectorGrant, ConnectorKey
from app.modules.permissions.schemas import (
    AccessList,
    GrantPublic,
    GrantRequest,
    IssuedKey,
    KeyPublic,
    KeyRequest,
)
from app.shared.principal import Principal


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def authenticate_key(session: Session, token: str) -> Principal | None:
    key = session.exec(
        select(ConnectorKey).where(ConnectorKey.digest == digest(token))
    ).first()
    if not key or key.expires_at <= datetime.now(UTC):
        return None
    connector = session.get(Connector, key.connector_id)
    if not connector or connector.is_deleted:
        return None
    owner = session.get(User, connector.owner_id)
    if not owner or not owner.is_active:
        return None
    return Principal(
        owner.id,
        key_id=key.id,
        key_connector_id=connector.id,
        key_can_write=key.can_write,
    )


@dataclass
class AccessService:
    """Manage grants and keys for a connector authorized by ConnectorService."""

    session: Session
    connector: Connector
    actor: Principal

    def list_access(self) -> AccessList:
        cid = self.connector.id
        grants = self.session.exec(
            select(ConnectorGrant, User.email)
            .join(User)
            .where(ConnectorGrant.connector_id == cid)
        ).all()
        keys = self.session.exec(
            select(ConnectorKey).where(ConnectorKey.connector_id == cid)
        ).all()
        return AccessList(
            grants=[
                GrantPublic(user_id=g.user_id, email=email, can_write=g.can_write)
                for g, email in grants
            ],
            keys=[KeyPublic.model_validate(k, from_attributes=True) for k in keys],
        )

    def grant(self, request: GrantRequest) -> GrantPublic:
        user = self.session.exec(
            select(User).where(User.email == request.email)
        ).first()
        if (
            not user
            or not user.is_active
            or user.is_superuser
            or user.id == self.connector.owner_id
        ):
            raise InvalidConnection(
                "Choose an active user who does not already manage this connection"
            )
        grant = self.session.get(
            ConnectorGrant, (self.connector.id, user.id), with_for_update=True
        )
        if grant is None or grant.can_write != request.can_write:
            AuditService(self.session).access(
                self.actor,
                self.connector.id,
                "grant.created" if grant is None else "grant.changed",
                grantee_id=user.id,
                can_write=request.can_write,
                previous_write=grant.can_write if grant else None,
            )
        if grant is None:
            grant = ConnectorGrant(connector_id=self.connector.id, user_id=user.id)
        grant.can_write = request.can_write
        self.session.add(grant)
        self.session.commit()
        return GrantPublic(user_id=user.id, email=user.email, can_write=grant.can_write)

    def revoke_grant(self, user_id: UUID) -> None:
        grant = self.session.get(
            ConnectorGrant, (self.connector.id, user_id), with_for_update=True
        )
        if not grant:
            raise ConnectorNotFound("Grant not found")
        AuditService(self.session).access(
            self.actor,
            self.connector.id,
            "grant.revoked",
            grantee_id=user_id,
            previous_write=grant.can_write,
        )
        self.session.delete(grant)
        self.session.commit()

    def issue(self, request: KeyRequest) -> IssuedKey:
        token = "ec_" + secrets.token_urlsafe(32)
        key = ConnectorKey(
            connector_id=self.connector.id,
            name=request.name,
            digest=digest(token),
            can_write=request.can_write,
            expires_at=datetime.now(UTC) + timedelta(days=request.days),
        )
        AuditService(self.session).access(
            self.actor,
            self.connector.id,
            "key.issued",
            key_id=key.id,
            can_write=key.can_write,
            expires_at=key.expires_at,
        )
        self.session.add(key)
        self.session.commit()
        return IssuedKey(
            id=key.id,
            name=key.name,
            expires_at=key.expires_at,
            can_write=key.can_write,
            token=token,
        )

    def revoke_key(self, key_id: UUID) -> None:
        key = self.session.get(ConnectorKey, key_id, with_for_update=True)
        if not key or key.connector_id != self.connector.id:
            raise ConnectorNotFound("Key not found")
        AuditService(self.session).access(
            self.actor,
            self.connector.id,
            "key.revoked",
            key_id=key.id,
            previous_write=key.can_write,
            expires_at=key.expires_at,
        )
        self.session.delete(key)
        self.session.commit()
