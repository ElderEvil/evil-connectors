"""Operator-only bootstrap and credential rotation for the projected report source."""

import argparse
import sys
from uuid import UUID

from sqlmodel import Session

from app import crud
from app.core.config import settings
from app.core.db import engine
from app.modules.connectors.models import Connector, ConnectorDriver
from app.modules.connectors.repository import ConnectorRepository
from app.modules.connectors.service import ConnectorService
from app.modules.permissions.schemas import KeyRequest
from app.shared.principal import Principal


def provision(session: Session) -> tuple[ConnectorService, UUID]:
    cid = settings.PROWLER_CONNECTION_ID
    url = settings.PROWLER_CONFIGMAP_URL
    if (
        not cid
        or url
        != "https://kubernetes.default.svc/api/v1/namespaces/posture/configmaps/prowler-report"
    ):
        raise ValueError("Configure the projected posture report and its connection ID")
    owner = crud.get_user_by_email(session=session, email=settings.FIRST_SUPERUSER)
    if not owner or not owner.is_active or not owner.is_superuser:
        raise ValueError("Bootstrap the application administrator first")
    repo = ConnectorRepository(session)
    existing = session.get(Connector, cid)
    if existing is None:
        repo.save(
            Connector(
                id=cid,
                owner_id=owner.id,
                name="Kubernetes · Prowler",
                driver=ConnectorDriver.KUBERNETES,
                endpoint=url,
            )
        )
        session.commit()
    elif (
        existing.owner_id != owner.id
        or existing.driver != ConnectorDriver.KUBERNETES
        or existing.is_deleted
        or existing.password_encrypted
        or existing.endpoint != url
    ):
        raise ValueError("Refusing to reuse a different or deleted connection")
    return ConnectorService(repo, Principal(owner.id)), cid


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "issue", "revoke"])
    parser.add_argument("--key-id", type=UUID)
    args = parser.parse_args()
    if args.action == "issue" and sys.stdout.isatty():
        parser.error(
            "Redirect the one-time credential to a private file or secret manager"
        )
    if args.action == "revoke" and not args.key_id:
        parser.error("Supply --key-id")
    with Session(engine) as session:
        service, cid = provision(session)
        if args.action == "issue":
            key = service.access(cid).issue(
                KeyRequest(name="Prowler importer", days=30, can_write=False)
            )
            sys.stderr.write(f"Key ID {key.id}, expires {key.expires_at.isoformat()}\n")
            sys.stdout.write(key.token)
        elif args.action == "revoke":
            service.access(cid).revoke_key(args.key_id)


if __name__ == "__main__":
    main()
