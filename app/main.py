"""Configuração da aplicação FastAPI e definição dos endpoints da API.

Este módulo resolve o banco de dados, inicializa a aplicação e expõe as rotas
HTTP usadas para criar, consultar, atualizar, concluir e excluir tarefas.
"""

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status

from app import database
from app.schemas import TaskCreate, TaskResponse, TaskUpdate


def create_app(database_path: str | Path | None = None) -> FastAPI:
    """Cria a API e permite escolher qual arquivo SQLite ela utilizará.

    O argumento database_path é útil, por exemplo, para os testes usarem um
    banco temporário em vez de alterar o banco normal do projeto.
    """

    # Define taskflow.db na pasta principal do projeto.
    # __file__ aponta para este arquivo; parents[1] sobe de app/ até a raiz.
    # Assim, o caminho não depende da pasta atual do terminal.
    default_path = Path(__file__).resolve().parents[1] / "taskflow.db"

    # Escolhe o caminho nesta ordem:
    # 1. o argumento database_path passado à função;
    # 2. a variável de ambiente TASKFLOW_DB_PATH;
    # 3. o caminho padrão definido acima.
    # resolve() normaliza o resultado para um caminho absoluto.
    environment_path = os.environ.get("TASKFLOW_DB_PATH")
    selected_database_path = database_path or (
        Path(environment_path) if environment_path else default_path
    )
    resolved_database_path = Path(selected_database_path).resolve()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        # Este contexto acompanha o período em que a API está em execução.
        # Antes de aceitar requisições, cria a tabela e o índice se necessário.
        database.initialize_database(resolved_database_path)
        yield

        # Ao terminar, o contexto é encerrado e a aplicação pode ser desligada.

    # Cria a aplicação FastAPI e define os dados que aparecem na documentação.
    # lifespan executa a inicialização do banco ao iniciar a aplicação.
    application = FastAPI(
        title="TaskFlow API",
        description="API REST para gerenciamento de tarefas.",
        version="0.1.0",
        lifespan=lifespan,
    )

    # Guarda o caminho do banco no estado compartilhado da aplicação.
    # As rotas recuperam esse valor sem precisar calcular o caminho novamente.
    application.state.database_path = resolved_database_path

    def get_database_path(request: Request) -> Path:
        """Retorna o caminho do banco associado a esta instância da API."""
        return request.app.state.database_path

    # Define uma dependência reutilizável para as rotas.
    # Depends instrui o FastAPI a chamar get_database_path e fornecer
    # o resultado ao endpoint que declarar um argumento DatabasePath.
    DatabasePath = Annotated[Path, Depends(get_database_path)]

    # GET /health verifica se a aplicação está respondendo.
    # Esta verificação não consulta o banco; ela só confirma que a API está ativa.
    @application.get("/health", tags=["saúde"])
    def health_check():
        """Informa que o processo da API está ativo e respondendo."""
        return {"status": "ok"}

    # POST /tarefas recebe no corpo JSON os dados para criar uma tarefa.
    # FastAPI valida esses dados com TaskCreate antes de chamar a função.
    # response_model define o formato da resposta e status 201 indica criação.
    @application.post(
        "/tarefas",
        response_model=TaskResponse,
        status_code=status.HTTP_201_CREATED,
        tags=["tarefas"],
    )
    def create_task(payload: TaskCreate, database_path: DatabasePath):
        """Pede à camada de banco de dados para criar e devolver a tarefa."""
        # payload já foi validado pelo schema; aqui encaminhamos os campos à camada SQL.
        return database.create_task(database_path, payload.titulo, payload.descricao)

    # GET /tarefas retorna uma lista e aceita filtros como parâmetros da URL.
    # Exemplo: /tarefas?concluida=false&q=estudar&limit=10&offset=0.
    # O response_model documenta e valida cada item retornado.
    @application.get("/tarefas", response_model=list[TaskResponse], tags=["tarefas"])
    def list_tasks(
        database_path: DatabasePath,
        # Filtro opcional: true para concluídas, false para pendentes.
        concluida: bool | None = None,
        # Texto opcional para busca; no máximo 200 caracteres.
        q: Annotated[str | None, Query(max_length=200)] = None,
        # Tamanho da página, limitado entre 1 e 100; padrão 50.
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        # Número de resultados a ignorar; não pode ser negativo.
        offset: Annotated[int, Query(ge=0)] = 0,
    ):
        """Lista tarefas com os filtros e limites recebidos pela URL."""
        # A rota recebe parâmetros HTTP; a consulta SQL está em database.py.
        return database.list_tasks(database_path, concluida, q, limit, offset)

    # GET /tarefas/{task_id} busca uma tarefa específica.
    # {task_id} é substituído pelo identificador informado na URL e convertido em inteiro.
    @application.get(
        "/tarefas/{task_id}", response_model=TaskResponse, tags=["tarefas"]
    )
    def read_task(task_id: int, database_path: DatabasePath):
        """Busca uma tarefa pelo ID ou responde com erro 404 quando inexistente."""
        # A camada de dados retorna None quando não encontra o identificador.
        task = database.get_task(database_path, task_id)
        if task is None:
            # HTTP 404 significa que o recurso solicitado não foi encontrado.
            raise HTTPException(status_code=404, detail="Tarefa não encontrada")
        return task

    # PATCH /tarefas/{task_id} altera parcialmente uma tarefa existente.
    # TaskUpdate valida os campos e seus limites antes da execução deste endpoint.
    @application.patch(
        "/tarefas/{task_id}",
        response_model=TaskResponse,
        tags=["tarefas"],
    )
    def update_task(task_id: int, payload: TaskUpdate, database_path: DatabasePath):
        """Atualiza apenas os campos enviados pelo cliente."""
        # exclude_unset=True inclui somente campos presentes no JSON.
        # Um campo ausente, portanto, não é interpretado como uma alteração.
        changes = payload.model_dump(exclude_unset=True)
        if not changes:
            # PATCH vazio não diz o que deve ser atualizado; 422 indica entrada inválida.
            raise HTTPException(
                status_code=422,
                detail="Informe ao menos um campo para atualizar",
            )

        # Atualiza o registro; None indica que o ID não existe no banco.
        task = database.update_task(database_path, task_id, changes)
        if task is None:
            raise HTTPException(status_code=404, detail="Tarefa não encontrada")
        return task

    # PATCH /tarefas/{task_id}/concluir marca a tarefa como concluída.
    # O identificador vem da URL; não é necessário enviar um corpo JSON.
    @application.patch(
        "/tarefas/{task_id}/concluir",
        response_model=TaskResponse,
        tags=["tarefas"],
    )
    def complete_task(task_id: int, database_path: DatabasePath):
        """Marca como concluída uma tarefa existente pelo seu ID."""
        # A regra de atualização e o SQL são tratados pela camada database.py.
        task = database.complete_task(database_path, task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="Tarefa não encontrada")
        return task

    # DELETE /tarefas/{task_id} remove a tarefa identificada pelo ID.
    # HTTP 204 confirma o sucesso sem retornar um corpo de resposta.
    @application.delete(
        "/tarefas/{task_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["tarefas"],
    )
    def delete_task(task_id: int, database_path: DatabasePath):
        """Exclui uma tarefa e confirma o sucesso com o status HTTP 204."""
        # A função retorna False quando não existe tarefa com esse identificador.
        if not database.delete_task(database_path, task_id):
            raise HTTPException(status_code=404, detail="Tarefa não encontrada")
        # HTTP 204 confirma a exclusão sem enviar conteúdo no corpo da resposta.
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    # Devolve a aplicação configurada para o servidor que vai executá-la.
    return application


# Cria a instância padrão que o Uvicorn carrega como "app.main:app".
# Os testes podem chamar create_app() separadamente para configurar outro banco.
app = create_app()
