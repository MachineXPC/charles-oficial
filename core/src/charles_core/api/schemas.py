"""Formatos de entrada validados. extra='forbid' recusa campos inesperados."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from ..domain.agentes import TipoEvento
from ..domain.tasks import NOTES_MAX, PROJECT_MAX, TITLE_MAX, Column, Priority


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_max_length=4096)


class LoginRequest(_In):
    username: Annotated[str, Field(min_length=1, max_length=64)]
    password: Annotated[str, Field(min_length=1, max_length=256)]
    kiosk: bool = False


class TotpRequest(_In):
    challenge: Annotated[str, Field(min_length=10, max_length=100)]
    code: Annotated[str, Field(pattern=r"^[0-9]{6}$")]


class UnlockRequest(_In):
    secret: Annotated[str, Field(min_length=1, max_length=256)]


class TaskCreateRequest(_In):
    title: Annotated[str, Field(min_length=1, max_length=TITLE_MAX * 2)]
    notes: Annotated[str, Field(max_length=NOTES_MAX * 2)] = ""
    column: Column = Column.NEXT
    priority: Priority = Priority.NORMAL
    project: Annotated[str | None, Field(max_length=PROJECT_MAX * 2)] = None
    due_date: date | None = None


class TaskUpdateRequest(_In):
    """Campos ausentes não mudam; project/due_date = null apagam o valor."""

    title: Annotated[str | None, Field(min_length=1, max_length=TITLE_MAX * 2)] = None
    notes: Annotated[str | None, Field(max_length=NOTES_MAX * 2)] = None
    priority: Priority | None = None
    project: Annotated[str | None, Field(max_length=PROJECT_MAX * 2)] = None
    due_date: date | None = None


class TaskMoveRequest(_In):
    column: Column


# ------------------------------------------------------------------ agentes (hook → Core)
class PassoRequest(_In):
    texto: Annotated[str, Field(min_length=1, max_length=400)]
    estado: Annotated[str, Field(pattern=r"^[a-z_]{1,20}$")]


class EventoAgenteRequest(_In):
    """O que o hook do Claude Code manda (scripts/agentes/charles_hook.py). Os textos são limpos
    e cortados no Core (segredos escondidos) antes de gravar ou mostrar."""

    agente: Annotated[str, Field(min_length=1, max_length=40)]
    sessao: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
    tipo: TipoEvento
    ferramenta: Annotated[str | None, Field(pattern=r"^[A-Za-z0-9_.:-]{1,64}$")] = None
    resumo: Annotated[str | None, Field(max_length=2000)] = None
    detalhe: Annotated[str | None, Field(max_length=8000)] = None
    worktree: Annotated[str | None, Field(max_length=1000)] = None
    branch: Annotated[str | None, Field(max_length=300)] = None
    modo_permissao: Annotated[str | None, Field(pattern=r"^[A-Za-z]{1,30}$")] = None
    chave: Annotated[str | None, Field(pattern=r"^[0-9a-f]{16,64}$")] = None
    plano: Annotated[list[PassoRequest] | None, Field(max_length=100)] = None
    opcoes: Annotated[list[Annotated[str, Field(min_length=1, max_length=200)]], Field(max_length=20)] = []
