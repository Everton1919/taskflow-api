# TaskFlow API

Backend REST para criar, consultar, filtrar, editar, concluir e excluir tarefas. A API usa FastAPI e SQLite e retorna dados em JSON.

## Requisitos

- Python 3.10 ou superior
- pip

## Instalação e execução

#### Windows (PowerShell)

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
py -m uvicorn app.main:app --reload
```

#### Linux

Na pasta do projeto:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

O banco `taskflow.db` é criado automaticamente na pasta do projeto. Para usar outro caminho, defina `TASKFLOW_DB_PATH` antes de iniciar a API. A variável vale apenas para a sessão atual do terminal.

No PowerShell:

```powershell
$env:TASKFLOW_DB_PATH = Join-Path $PWD "dados\taskflow.db"
```

No Linux:

```bash
export TASKFLOW_DB_PATH="$PWD/dados/taskflow.db"
```

Documentação interativa: <http://127.0.0.1:8000/docs>

## Endpoints

| Método | Endpoint | Descrição |
| --- | --- | --- |
| `GET` | `/health` | Verifica se a API está disponível |
| `POST` | `/tarefas` | Cria uma tarefa |
| `GET` | `/tarefas` | Lista tarefas |
| `GET` | `/tarefas/{task_id}` | Busca uma tarefa |
| `PATCH` | `/tarefas/{task_id}` | Atualiza título e/ou descrição |
| `PATCH` | `/tarefas/{task_id}/concluir` | Marca uma tarefa como concluída |
| `DELETE` | `/tarefas/{task_id}` | Exclui uma tarefa |

`GET /tarefas` aceita os filtros opcionais `concluida` (`true`/`false`) e `q` (busca no título e na descrição), além de `limit` (1 a 100, padrão 50) e `offset` (padrão 0).

Exemplo de criação:

```json
{
  "titulo": "Preparar apresentação",
  "descricao": "Revisar os slides"
}
```

## Testes

```powershell
py -m pip install -r requirements-dev.txt
py -m pytest
py -m ruff check .
py -m ruff format --check .
py -m mypy app tests
```
