import json
from unittest.mock import Mock
from uuid import uuid4

import pytest
from evillab_kit import DomainError, domain_error_response
from fastapi import FastAPI
from fastapi.testclient import TestClient

pytest.importorskip("pydantic_ai")

from pydantic_ai import ModelResponse, ToolCallPart, UserError
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel

from app.ai.schema import schema_agent
from app.core.config import settings
from app.modules.connectors.adapters import SQLAdapter
from app.modules.connectors.models import Connector
from app.modules.connectors.routes import get_connector_service, router
from app.modules.connectors.schemas import CatalogColumn
from app.modules.connectors.service import ConnectorService
from app.shared.principal import Principal


@pytest.fixture
def workspace(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "AI_ENABLED", True)
    connector = Connector(
        name="private", owner_id=uuid4(), host="hidden", password_encrypted="secret"
    )
    repo = Mock()
    repo.get.return_value = connector
    repo.grant.return_value = None
    service = ConnectorService(repo, Principal(connector.owner_id))
    adapter = Mock(spec=SQLAdapter)
    adapter.list_columns.return_value = [
        CatalogColumn(
            name="id",
            data_type="INTEGER",
            nullable=False,
            default="secret",
            is_primary_key=True,
            ordinal_position=1,
        )
    ]
    monkeypatch.setattr(
        "app.modules.connectors.service._adapter_for", lambda _: adapter
    )
    app = FastAPI()
    app.include_router(router)
    app.add_exception_handler(DomainError, domain_error_response)
    app.dependency_overrides[get_connector_service] = lambda: service
    with TestClient(app) as client:
        yield client, f"/connectors/{connector.id}/assistant", service, adapter


QUESTION = {"schema_name": "public", "table": "notes", "question": "Count notes"}


def test_only_schema_reaches_model(workspace):
    client, path, _, adapter = workspace

    def model(messages: list, info: AgentInfo) -> ModelResponse:
        assert not info.function_tools
        user = next(
            part
            for m in messages
            for part in m.parts
            if part.part_kind == "user-prompt"
        )
        assert json.loads(user.content) == {
            **QUESTION,
            "dialect": "postgres",
            "columns": [
                {
                    "name": "id",
                    "data_type": "INTEGER",
                    "nullable": False,
                    "is_primary_key": True,
                }
            ],
        }
        return ModelResponse(
            parts=[
                ToolCallPart(
                    "final_result",
                    {"answer": "Count rows", "sql": "SELECT count(*) FROM notes"},
                )
            ]
        )

    with schema_agent.override(model=FunctionModel(model)):
        response = client.post(path, json=QUESTION)
    assert response.status_code == 200
    assert response.json()["sql"] == "SELECT count(*) FROM notes"
    assert [call[0] for call in adapter.method_calls] == ["list_columns"]


@pytest.mark.parametrize("sql", ["DROP TABLE notes", "SELECT 1; DELETE FROM notes"])
def test_discard_invalid_draft(workspace, sql):
    client, path, _, _ = workspace
    with schema_agent.override(
        model=TestModel(custom_output_args={"answer": "Example", "sql": sql})
    ):
        assert client.post(path, json=QUESTION).json() == {
            "answer": "Example",
            "sql": None,
        }


def test_no_access_or_disabled(workspace, monkeypatch):
    client, path, service, adapter = workspace
    service.principal = Principal(uuid4())
    assert client.post(path, json=QUESTION).status_code == 403
    service.principal = Principal(
        uuid4(), key_connector_id=service.repository.get.return_value.id
    )
    assert client.post(path, json=QUESTION).status_code == 403
    monkeypatch.setattr(settings, "AI_ENABLED", False)
    assert client.post(path, json=QUESTION).status_code == 404
    assert client.post(path, json={**QUESTION, "rows": []}).status_code == 422
    adapter.list_columns.assert_not_called()


def test_missing_columns_and_provider_error(workspace):
    client, path, _, adapter = workspace

    def fail(_messages: list, _info: AgentInfo) -> ModelResponse:
        raise UserError("sensitive provider error")

    with schema_agent.override(model=FunctionModel(fail)):
        response = client.post(path, json=QUESTION)
        assert response.status_code == 503
        assert "sensitive" not in response.text
        adapter.list_columns.return_value = []
        assert client.post(path, json=QUESTION).status_code == 404
