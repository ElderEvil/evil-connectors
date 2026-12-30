from dataclasses import dataclass

from app.modules.connectors.errors import AccessDenied
from app.modules.connectors.models import Connector
from app.modules.permissions.models import ConnectorGrant
from app.shared.principal import Principal


@dataclass(frozen=True)
class Rights:
    write: bool
    manage: bool = False


def rights_for(
    actor: Principal, connector: Connector, grant: ConnectorGrant | None
) -> Rights:
    if actor.key_connector_id is not None:
        if actor.key_connector_id == connector.id:
            return Rights(actor.key_can_write)
    elif actor.is_superuser or actor.user_id == connector.owner_id:
        return Rights(write=True, manage=True)
    elif (
        grant and grant.user_id == actor.user_id and grant.connector_id == connector.id
    ):
        return Rights(grant.can_write)
    raise AccessDenied("Not enough permissions")
