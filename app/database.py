"""Acesso ao banco de dados SQLite da API TaskFlow.

Este módulo concentra a criação do banco, o gerenciamento das conexões e todas
as operações CRUD relacionadas às tarefas. Os demais módulos não executam SQL
diretamente e utilizam estas funções como camada de acesso aos dados.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path


@contextmanager
def database_connection(database_path: Path) -> Iterator[sqlite3.Connection]:
    """Abre uma conexão segura e gerencia commit, rollback e fechamento.

    O gerenciador de contexto:
    - cria o diretório do arquivo, caso ele ainda não exista;
    - conecta ao SQLite com tempo máximo de espera para bloqueios;
    - faz com que as linhas retornadas possam ser acessadas por nome de coluna;
    - habilita chaves estrangeiras e espera configurada para transações ocupadas;
    - confirma a alteração quando tudo termina com sucesso;
    - desfaz as alterações caso ocorra uma exceção;
    - sempre fecha a conexão ao encerrar o bloco.
    """

    # Garante que o diretório pai exista antes de sqlite3 tentar criar o arquivo.
    database_path.parent.mkdir(parents=True, exist_ok=True)

    # timeout=5 limita a espera quando o banco estiver temporariamente bloqueado.
    connection = sqlite3.connect(database_path, timeout=5)

    # sqlite3.Row permite converter resultados para dict e acessar colunas por nome.
    connection.row_factory = sqlite3.Row

    try:
        # Impede operações que violariam relações declaradas com FOREIGN KEY.
        connection.execute("PRAGMA foreign_keys = ON")

        # Faz o SQLite aguardar até cinco segundos por uma alteração concorrente.
        connection.execute("PRAGMA busy_timeout = 5000")

        # Entrega a conexão ao bloco "with" e mantém a transação aberta.
        yield connection

        # Só chega aqui se o bloco terminado não lançou exceção.
        connection.commit()
    except Exception:
        # Cancela todas as alterações realizadas durante o bloco com falha.
        connection.rollback()
        raise
    finally:
        # Libera o arquivo e os recursos associados à conexão.
        connection.close()


def initialize_database(database_path: Path) -> None:
    """Cria a tabela e o índice necessários caso ainda não existam."""

    with database_connection(database_path) as connection:
        # Ativa modo WAL para melhor concorrência entre leituras e escritas.
        connection.execute("PRAGMA journal_mode = WAL")

        # IF NOT EXISTS permite chamar esta função várias vezes sem erro.
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS tarefas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                titulo TEXT NOT NULL CHECK (length(titulo) BETWEEN 1 AND 200),
                descricao TEXT CHECK (descricao IS NULL OR length(descricao) <= 2000),
                concluida INTEGER NOT NULL DEFAULT 0 CHECK (concluida IN (0, 1)),
                criado_em TEXT NOT NULL,
                atualizado_em TEXT NOT NULL
            )
            """
        )

        # O índice acelera filtros pela coluna que indica se uma tarefa foi concluída.
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_tarefas_concluida ON tarefas (concluida)"
        )


def _now() -> str:
    """Retorna o instante atual em UTC no formato ISO 8601."""

    return datetime.now(UTC).isoformat()


def _escape_like(value: str) -> str:
    """Escapa caracteres especiais usados pelo operador LIKE do SQLite."""

    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _task_from_row(row: sqlite3.Row | None) -> dict | None:
    """Converte uma linha do SQLite em um dicionário JSON-compatível."""

    # Uma consulta pode não encontrar nenhuma linha; nesse caso não há tarefa.
    if row is None:
        return None

    # dict(row) transforma os nomes e valores das colunas em um dicionário.
    task = dict(row)

    # SQLite não possui tipo booleano nativo: converte 0/1 para False/True.
    task["concluida"] = bool(task["concluida"])
    return task


def create_task(database_path: Path, titulo: str, descricao: str | None) -> dict:
    """Insere uma nova tarefa e retorna a linha completa criada."""

    # Os dois campos de data começam iguais no momento da criação.
    now = _now()

    with database_connection(database_path) as connection:
        # Parâmetros "?" evitam interpolação direta e protegem contra SQL injection.
        cursor = connection.execute(
            """
            INSERT INTO tarefas (titulo, descricao, criado_em, atualizado_em)
            VALUES (?, ?, ?, ?)
            """,
            (titulo, descricao, now, now),
        )

        # Recupera a tarefa pelo identificador gerado pelo AUTOINCREMENT.
        row = connection.execute(
            "SELECT * FROM tarefas WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()

    # A inserção acabou de ocorrer, então a conversão deveria sempre encontrar uma linha.
    task = _task_from_row(row)
    assert task is not None
    return task


def list_tasks(
    database_path: Path,
    concluida: bool | None,
    q: str | None,
    limit: int,
    offset: int,
) -> list[dict]:
    """Lista tarefas filtradas e paginadas, das mais recentes para as antigas."""

    # conditions contém partes dinâmicas da cláusula WHERE.
    conditions = []

    # parameters guarda os valores correspondentes aos placeholders da consulta.
    parameters: list[object] = []

    # Se concluida foi fornecido, filtra registros iguais a 1 (true) ou 0 (false).
    if concluida is not None:
        conditions.append("concluida = ?")
        parameters.append(int(concluida))

    # Texto vazio ou composto apenas por espaços não deve criar filtro de busca.
    if q and q.strip():
        # Busca uma correspondência parcial no título ou na descrição.
        conditions.append("(titulo LIKE ? ESCAPE '\\' OR descricao LIKE ? ESCAPE '\\')")
        search = f"%{_escape_like(q.strip())}%"
        parameters.extend((search, search))

    # Monta WHERE somente quando existe pelo menos uma condição ativa.
    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    # LIMIT controla o tamanho da página e OFFSET controla quantos itens saltar.
    parameters.extend((limit, offset))

    with database_connection(database_path) as connection:
        rows = connection.execute(
            f"""
            SELECT * FROM tarefas
            {where_clause}
            ORDER BY id DESC
            LIMIT ? OFFSET ?
            """,
            parameters,
        ).fetchall()

    # Converte cada linha retornada para o formato usado pela API.
    return [task for row in rows if (task := _task_from_row(row)) is not None]


def get_task(database_path: Path, task_id: int) -> dict | None:
    """Busca uma tarefa pelo identificador ou retorna None quando não existe."""

    with database_connection(database_path) as connection:
        row = connection.execute(
            "SELECT * FROM tarefas WHERE id = ?", (task_id,)
        ).fetchone()
    return _task_from_row(row)


def update_task(
    database_path: Path, task_id: int, changes: dict[str, str | None]
) -> dict | None:
    """Atualiza somente título e descrição e registra a data de alteração."""

    # Define explicitamente quais campos podem ser alterados por esta operação.
    allowed_fields = {"titulo", "descricao"}

    # Mantém apenas as mudanças cujo nome pertence ao conjunto permitido.
    fields = [field for field in changes if field in allowed_fields]

    # Uma alteração sem campos conhecidos retorna o estado atual da tarefa.
    if not fields:
        return get_task(database_path, task_id)

    # Cria uma atribuição SQL para cada campo enviado.
    assignments = [f"{field} = ?" for field in fields]

    # Os valores têm a mesma ordem das atribuições SQL criadas acima.
    values: list[object] = [changes[field] for field in fields]

    # Toda atualização real também altera o timestamp atualizado_em.
    assignments.append("atualizado_em = ?")

    # task_id é o último parâmetro usado pela cláusula WHERE.
    values.extend((_now(), task_id))

    with database_connection(database_path) as connection:
        connection.execute(
            f"UPDATE tarefas SET {', '.join(assignments)} WHERE id = ?", values
        )

        # Lê novamente o registro para devolver o estado completo já atualizado.
        row = connection.execute(
            "SELECT * FROM tarefas WHERE id = ?", (task_id,)
        ).fetchone()
    return _task_from_row(row)


def complete_task(database_path: Path, task_id: int) -> dict | None:
    """Marca uma tarefa como concluída sem alterar tarefas já concluídas."""

    with database_connection(database_path) as connection:
        connection.execute(
            """
            UPDATE tarefas
            SET concluida = 1,
                atualizado_em = CASE
                    WHEN concluida = 0 THEN ?
                    ELSE atualizado_em
                END
            WHERE id = ?
            """,
            (_now(), task_id),
        )

        # Recupera o registro para confirmar o estado atual ou identificar tarefa inexistente.
        row = connection.execute(
            "SELECT * FROM tarefas WHERE id = ?", (task_id,)
        ).fetchone()
    return _task_from_row(row)


def delete_task(database_path: Path, task_id: int) -> bool:
    """Remove uma tarefa pelo identificador e indica se alguma linha foi excluída."""

    with database_connection(database_path) as connection:
        cursor = connection.execute("DELETE FROM tarefas WHERE id = ?", (task_id,))

    # cursor.rowcount informa quantas linhas a instrução DELETE afetou.
    return cursor.rowcount > 0
