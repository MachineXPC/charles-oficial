from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum, StrEnum

from .errors import ValidationFailedError, WipLimitExceededError

TITLE_MAX = 200
NOTES_MAX = 2000
PROJECT_MAX = 30
SOON_DAYS = 2
_WHITESPACE = re.compile(r"\s+")
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_PROJECT_RE = re.compile(r"^[\w .+#&/-]+$")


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


class DueState(StrEnum):
    OVERDUE = "overdue"
    TODAY = "today"
    SOON = "soon"
    LATER = "later"


class _Unset(Enum):
    UNSET = "unset"


UNSET = _Unset.UNSET  # "não mexer neste campo" (diferente de None, que significa "apagar")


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
    project: str | None = None
    due_date: date | None = None
    project_id: int | None = None
    parent_id: int | None = None  # subtarefa: aponta para a tarefa principal (1 nível só)

    @property
    def is_subtask(self) -> bool:
        return self.parent_id is not None


@dataclass(frozen=True, slots=True)
class TaskDraft:
    title: str
    notes: str = ""
    column: Column = Column.NEXT
    priority: Priority = Priority.NORMAL
    project: str | None = None
    due_date: date | None = None
    parent_id: int | None = None


@dataclass(frozen=True, slots=True)
class TaskPatch:
    title: str | None = None
    notes: str | None = None
    priority: Priority | None = None
    project: str | _Unset | None = UNSET
    due_date: date | _Unset | None = UNSET


@dataclass(frozen=True, slots=True)
class ProjectSummary:
    name: str
    open_tasks: int
    overdue: int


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


def clean_project(raw: str | None) -> str | None:
    """Projeto é um rótulo curto (ex.: Homelab, ADS, Trabalho). Vazio = sem projeto."""
    if raw is None:
        return None
    project = _WHITESPACE.sub(" ", _CONTROL_CHARS.sub("", raw)).strip()
    if not project:
        return None
    if len(project) > PROJECT_MAX:
        raise ValidationFailedError(f"O nome do projeto pode ter no máximo {PROJECT_MAX} caracteres.")
    if not _PROJECT_RE.fullmatch(project):
        raise ValidationFailedError("Projeto: use letras, números, espaço e . + # & / - _")
    return project


def validate_due_date(due: date | None, today: date) -> date | None:
    if due is not None and not (date(today.year - 1, 1, 1) <= due <= date(today.year + 10, 12, 31)):
        raise ValidationFailedError("Prazo fora do intervalo aceitável.")
    return due


def due_state(task: Task, today: date) -> DueState | None:
    """Situação do prazo. Tarefa concluída ou sem prazo não tem situação."""
    if task.due_date is None or task.column is Column.DONE:
        return None
    days = (task.due_date - today).days
    if days < 0:
        return DueState.OVERDUE
    if days == 0:
        return DueState.TODAY
    if days <= SOON_DAYS:
        return DueState.SOON
    return DueState.LATER


def ensure_wip_capacity(target: Column, tasks_in_doing: int, wip_limit: int) -> None:
    """Limite de trabalho em andamento: força foco em poucas coisas por vez.
    Conta só tarefas principais: subtarefas são o checklist de uma tarefa que já está ali."""
    if target is Column.DOING and wip_limit > 0 and tasks_in_doing >= wip_limit:
        raise WipLimitExceededError(
            f"Você já tem {tasks_in_doing} tarefa(s) em 'Fazendo' (limite {wip_limit}). "
            "Termine ou devolva uma antes de começar outra."
        )
