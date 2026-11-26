"""Formatos de entrada validados. extra='forbid' recusa campos inesperados."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from ..domain.projects import (
    CONTEXT_MAX,
    DESCRIPTION_MAX,
    ENTRY_BODY_MAX,
    ENTRY_TITLE_MAX,
    OBJECTIVES_MAX,
    REPO_URL_MAX,
    URL_MAX,
    EntryKind,
    EntryStatus,
    ProjectStatus,
)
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
    parent_id: Annotated[int | None, Field(ge=1, le=2**31)] = None  # cria como subtarefa desta tarefa


class TaskUpdateRequest(_In):
    """Campos ausentes não mudam; project/due_date = null apagam o valor."""

    title: Annotated[str | None, Field(min_length=1, max_length=TITLE_MAX * 2)] = None
    notes: Annotated[str | None, Field(max_length=NOTES_MAX * 2)] = None
    priority: Priority | None = None
    project: Annotated[str | None, Field(max_length=PROJECT_MAX * 2)] = None
    due_date: date | None = None


class TaskMoveRequest(_In):
    column: Column


class _LongIn(BaseModel):
    """Textos longos (contexto, registros): o limite de cada campo vem do domínio."""

    model_config = ConfigDict(extra="forbid", str_max_length=ENTRY_BODY_MAX * 2)


class ProjectCreateRequest(_LongIn):
    name: Annotated[str, Field(min_length=1, max_length=PROJECT_MAX * 2)]
    description: Annotated[str, Field(max_length=DESCRIPTION_MAX * 2)] = ""
    objectives: Annotated[str, Field(max_length=OBJECTIVES_MAX * 2)] = ""
    context: Annotated[str, Field(max_length=CONTEXT_MAX * 2)] = ""
    repo_url: Annotated[str | None, Field(max_length=REPO_URL_MAX * 2)] = None


class ProjectUpdateRequest(_LongIn):
    """Campos ausentes não mudam; repo_url = null apaga o link."""

    name: Annotated[str | None, Field(min_length=1, max_length=PROJECT_MAX * 2)] = None
    description: Annotated[str | None, Field(max_length=DESCRIPTION_MAX * 2)] = None
    objectives: Annotated[str | None, Field(max_length=OBJECTIVES_MAX * 2)] = None
    context: Annotated[str | None, Field(max_length=CONTEXT_MAX * 2)] = None
    status: ProjectStatus | None = None
    repo_url: Annotated[str | None, Field(max_length=REPO_URL_MAX * 2)] = None


class EntryCreateRequest(_LongIn):
    kind: EntryKind
    title: Annotated[str, Field(min_length=1, max_length=ENTRY_TITLE_MAX * 2)]
    body: Annotated[str, Field(max_length=ENTRY_BODY_MAX * 2)] = ""
    status: EntryStatus = EntryStatus.OPEN
    url: Annotated[str | None, Field(max_length=URL_MAX * 2)] = None
    happens_on: date | None = None
    parent_id: Annotated[int | None, Field(ge=1, le=2**31)] = None


class EntryUpdateRequest(_LongIn):
    """Campos ausentes não mudam; url/happens_on = null apagam o valor."""

    title: Annotated[str | None, Field(min_length=1, max_length=ENTRY_TITLE_MAX * 2)] = None
    body: Annotated[str | None, Field(max_length=ENTRY_BODY_MAX * 2)] = None
    status: EntryStatus | None = None
    url: Annotated[str | None, Field(max_length=URL_MAX * 2)] = None
    happens_on: date | None = None
