from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from .errors import ValidationFailedError, WipLimitExceededError

TITLE_MAX = 200
NOTES_MAX = 2000
_WHITESPACE = re.compile(r"\s+")
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class Column(StrEnum):
    SOMEDAY = "someday"
    NEXT = "next"
    DOING = "doing"
    DONE = "done"


class Priority(StrEnum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"


@dataclass(frozen=True, slots=True)
class Task:
    id: int
    title: str
    notes: str
    column: Column
    priority: Priority
    position: int
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


@dataclass(frozen=True, slots=True)
class TaskDraft:
    title: str
    notes: str = ""
    column: Column = Column.NEXT
    priority: Priority = Priority.NORMAL


@dataclass(frozen=True, slots=True)
class TaskPatch:
    title: str | None = None
    notes: str | None = None
    priority: Priority | None = None


def clean_title(raw: str) -> str:
    title = _WHITESPACE.sub(" ", _CONTROL_CHARS.sub("", raw)).strip()
    if not title:
        raise ValidationFailedError("O título da tarefa não pode ficar vazio.")
    if len(title) > TITLE_MAX:
        raise ValidationFailedError(f"O título pode ter no máximo {TITLE_MAX} caracteres.")
    return title


def clean_notes(raw: str) -> str:
    notes = _CONTROL_CHARS.sub("", raw).strip()
    if len(notes) > NOTES_MAX:
        raise ValidationFailedError(f"As anotações podem ter no máximo {NOTES_MAX} caracteres.")
    return notes


def ensure_wip_capacity(target: Column, tasks_in_doing: int, wip_limit: int) -> None:
    """Limite de trabalho em andamento: força foco em poucas coisas por vez."""
    if target is Column.DOING and wip_limit > 0 and tasks_in_doing >= wip_limit:
        raise WipLimitExceededError(
            f"Você já tem {tasks_in_doing} tarefa(s) em 'Fazendo' (limite {wip_limit}). "
            "Termine ou devolva uma antes de começar outra."
        )
