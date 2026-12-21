"""Testes de integração HTTP da API TaskFlow usando banco SQLite temporário."""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def client(tmp_path):
    """Cria um cliente isolado com um banco temporário para cada teste."""
    application = create_app(tmp_path / "test_taskflow.db")
    with TestClient(application) as test_client:
        yield test_client


def test_task_crud_and_completion(client):
    """Verifica criação, atualização, conclusão, busca e exclusão de uma tarefa."""
    created = client.post(
        "/tarefas",
        json={"titulo": "Estudar FastAPI", "descricao": "Criar uma API"},
    )
    assert created.status_code == 201
    task = created.json()
    task_id = task["id"]
    assert task["concluida"] is False

    updated = client.patch(f"/tarefas/{task_id}", json={"descricao": "API com SQLite"})
    assert updated.status_code == 200
    assert updated.json()["descricao"] == "API com SQLite"

    completed = client.patch(f"/tarefas/{task_id}/concluir")
    assert completed.status_code == 200
    assert completed.json()["concluida"] is True

    fetched = client.get(f"/tarefas/{task_id}")
    assert fetched.status_code == 200
    assert fetched.json()["titulo"] == "Estudar FastAPI"

    deleted = client.delete(f"/tarefas/{task_id}")
    assert deleted.status_code == 204
    assert client.get(f"/tarefas/{task_id}").status_code == 404


def test_task_list_filters_and_pagination(client):
    """Verifica busca por texto, filtro de conclusão e paginação."""
    client.post("/tarefas", json={"titulo": "Comprar café"})
    client.post(
        "/tarefas",
        json={"titulo": "Ler documentação", "descricao": "FastAPI e SQLite"},
    )

    tasks = client.get("/tarefas", params={"q": "SQLite", "concluida": "false"})
    assert tasks.status_code == 200
    assert [task["titulo"] for task in tasks.json()] == ["Ler documentação"]

    paginated = client.get("/tarefas", params={"limit": 1, "offset": 1})
    assert paginated.status_code == 200
    assert len(paginated.json()) == 1


def test_search_treats_wildcards_as_literal_text(client):
    """Verifica que % e _ não são curingas da busca."""
    client.post("/tarefas", json={"titulo": "Tarefa normal"})
    client.post("/tarefas", json={"titulo": "Tarefa 100%"})
    client.post("/tarefas", json={"titulo": "Tarefa 100_azul"})

    percent = client.get("/tarefas", params={"q": "100%"})
    underscore = client.get("/tarefas", params={"q": "100_"})

    assert percent.status_code == 200
    assert [task["titulo"] for task in percent.json()] == ["Tarefa 100%"]
    assert underscore.status_code == 200
    assert [task["titulo"] for task in underscore.json()] == ["Tarefa 100_azul"]


def test_health_validation_and_missing_resource_responses(client):
    """Verifica saúde, validações adicionais e recursos inexistentes."""
    assert client.get("/health").json() == {"status": "ok"}

    invalid_field = client.post("/tarefas", json={"titulo": "Teste", "extra": True})
    assert invalid_field.status_code == 422

    null_title = client.patch("/tarefas/1", json={"titulo": None})
    assert null_title.status_code == 422

    invalid_limit = client.get("/tarefas", params={"limit": 101})
    assert invalid_limit.status_code == 422

    missing_delete = client.delete("/tarefas/999")
    assert missing_delete.status_code == 404


def test_validation_and_missing_task_responses(client):
    """Verifica validações de entrada e respostas para recursos inexistentes."""
    invalid = client.post("/tarefas", json={"titulo": ""})
    assert invalid.status_code == 422

    empty_patch = client.patch("/tarefas/1", json={})
    assert empty_patch.status_code == 422

    missing = client.patch("/tarefas/999/concluir")
    assert missing.status_code == 404


def test_complete_task_is_idempotent(client):
    """Verifica que concluir uma tarefa já concluída não altera atualizado_em."""
    created = client.post("/tarefas", json={"titulo": "Tarefa idempotente"})
    assert created.status_code == 201
    task_id = created.json()["id"]

    first_complete = client.patch(f"/tarefas/{task_id}/concluir")
    assert first_complete.status_code == 200
    first_updated_at = first_complete.json()["atualizado_em"]

    second_complete = client.patch(f"/tarefas/{task_id}/concluir")
    assert second_complete.status_code == 200
    assert second_complete.json()["concluida"] is True
    assert second_complete.json()["atualizado_em"] == first_updated_at


def test_patch_can_clear_description_and_validates_limits(client):
    """Verifica limpeza de descrição com null e limites de tamanho/paginação."""
    created = client.post(
        "/tarefas",
        json={"titulo": "Com descrição", "descricao": "Texto inicial"},
    )
    assert created.status_code == 201
    task_id = created.json()["id"]

    cleared = client.patch(f"/tarefas/{task_id}", json={"descricao": None})
    assert cleared.status_code == 200
    assert cleared.json()["descricao"] is None

    too_long_title = client.post("/tarefas", json={"titulo": "a" * 201})
    assert too_long_title.status_code == 422

    too_long_desc = client.post(
        "/tarefas",
        json={"titulo": "Válido", "descricao": "b" * 2001},
    )
    assert too_long_desc.status_code == 422

    assert client.get("/tarefas", params={"limit": 0}).status_code == 422
    assert client.get("/tarefas", params={"offset": -1}).status_code == 422
