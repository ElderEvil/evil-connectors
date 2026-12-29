class ConnectorError(Exception):
    """A connector operation failed with a user-facing message."""


class ConnectorNotFound(ConnectorError):
    pass


class AccessDenied(ConnectorError):
    pass


class DuplicateName(ConnectorError):
    pass


class InvalidConnection(ConnectorError):
    pass
