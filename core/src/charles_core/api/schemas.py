"""Formatos de entrada validados. extra='forbid' recusa campos inesperados."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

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
