"""Modelos Pydantic usados para validar dados HTTP da API TaskFlow."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator


class TaskCreate(BaseModel):
    """Representa o corpo JSON válido para criação de uma tarefa."""

    # Rejeita campos extras e remove espaços das extremidades das strings.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    # Um título é obrigatório e deve ter entre 1 e 200 caracteres.
    titulo: str = Field(min_length=1, max_length=200)

    # A descrição é opcional e limitada a 2000 caracteres.
    descricao: str | None = Field(default=None, max_length=2000)


class TaskUpdate(BaseModel):
    """Representa os campos opcionais que podem ser atualizados."""

    # Mantém o mesmo tratamento de espaços e campos extras da criação.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    # Campos ausentes ficam com None, mas o validador impede uso explícito de null.
    titulo: str | None = Field(default=None, min_length=1, max_length=200)
    descricao: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="before")
    @classmethod
    def reject_null_title(cls, values):
        """Impede que "titulo": null apague ou invalide o título."""
        if isinstance(values, dict) and values.get("titulo", ...) is None:
            raise ValueError("titulo não pode ser nulo")
        return values


class TaskResponse(BaseModel):
    """Define o formato completo retornado pela API para uma tarefa."""

    id: int
    titulo: str
    descricao: str | None
    concluida: bool

    # Pydantic interpreta os textos ISO 8601 armazenados pelo SQLite como datetime.
    criado_em: datetime
    atualizado_em: datetime
