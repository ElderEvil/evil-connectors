from unittest.mock import Mock, patch
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.modules.connectors.adapters import AdapterError, SQLAdapter
from app.modules.connectors.errors import AccessDenied
from app.modules.connectors.models import Connector
from app.modules.connectors.repository import ConnectorRepository
from app.modules.connectors.schemas import ExecuteRequest, QueryRequest
from app.modules.connectors.service import ConnectorService
from app.modules.execution.service import ExecutionService
from app.shared.principal import Principal


@pytest.mark.parametrize("write", [False, True])
def test_other_owner_denied_before_adapter_creation(write: bool) -> None:
    repository = Mock(spec=ConnectorRepository)
    repository.grant.return_value = None
    connector = Connector(name="private", owner_id=uuid4())
    repository.get.return_value = connector
    service = ExecutionService(ConnectorService(repository, Principal(uuid4())))
    with patch("app.modules.connectors.service.build_adapter") as build:
        with pytest.raises(AccessDenied):
            if write:
                service.execute_connector_statement(
                    connector.id, ExecuteRequest(sql="DELETE FROM notes")
                )
            else:
                service.execute_connector_query(
                    connector.id, QueryRequest(sql="SELECT 1")
                )
        build.assert_not_called()


def test_execution_mode_and_limits() -> None:
    connectors = Mock(spec=ConnectorService)
    connectors.repository = Mock()
    connectors.principal = Principal(uuid4())
    adapter = Mock(spec=SQLAdapter)
    connectors.query_adapter_for.return_value = adapter
    connectors.adapter_for.return_value = adapter
    service = ExecutionService(connectors)
    key = uuid4()
    service.execute_connector_query(key, QueryRequest(sql="SELECT 1;", max_rows=7))
    connectors.query_adapter_for.assert_called_once_with(key)
    adapter.execute_query.assert_called_once_with("SELECT 1", max_rows=7)
    adapter.execute_statement.assert_not_called()
    service.execute_connector_statement(key, ExecuteRequest(sql="DELETE FROM notes"))
    adapter.execute_statement.assert_called_once_with("DELETE FROM notes", max_rows=500)


def test_invalid_statements_never_reach_driver() -> None:
    connectors = Mock(spec=ConnectorService)
    connectors.repository = Mock()
    connectors.principal = Principal(uuid4())
    adapter = Mock(spec=SQLAdapter)
    connectors.query_adapter_for.return_value = adapter
    connectors.adapter_for.return_value = adapter
    service = ExecutionService(connectors)
    with pytest.raises(AdapterError):
        service.execute_connector_query(uuid4(), QueryRequest(sql="DELETE FROM notes"))
    with pytest.raises(AdapterError):
        service.execute_connector_statement(
            uuid4(), ExecuteRequest(sql="SELECT 1; SELECT 2")
        )
    with pytest.raises(ValidationError):
        QueryRequest(sql="SELECT 1", max_rows=2001)
    assert not adapter.mock_calls


def test_write_requires_audit_reservation() -> None:
    from sqlalchemy.exc import SQLAlchemyError

    connectors = Mock(spec=ConnectorService)
    connectors.repository = Mock()
    connectors.principal = Principal(uuid4())
    connectors.repository.session.commit.side_effect = SQLAlchemyError()
    with pytest.raises(SQLAlchemyError):
        ExecutionService(connectors).execute_connector_statement(
            uuid4(), ExecuteRequest(sql="DELETE FROM notes")
        )
    connectors.adapter_for.return_value.execute_statement.assert_not_called()
