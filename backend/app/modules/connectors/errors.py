from evillab_kit import AccessDenied as AccessDenied
from evillab_kit import Conflict, InvalidInput, NotFound


class ConnectorNotFound(NotFound):
    pass


class DuplicateName(Conflict):
    pass


class InvalidConnection(InvalidInput):
    pass
