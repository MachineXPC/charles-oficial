from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, date, tzinfo

from ..domain.tasks import (
    UNSET,
    Column,
    DueState,
    Priority,
    ProjectSummary,
    Task,
    TaskDraft,
    TaskPatch,
    clean_notes,
    clean_project,
    clean_title,
    due_state,
    ensure_wip_capacity,
    validate_due_date,
)
from .ports import Clock, TaskRepository

_PRIORITY_ORDER = {Priority.URGENT: 0, Priority.HIGH: 1, Priority.NORMAL: 2, Priority.LOW: 3}
_COLUMN_ORDER = {Column.DOING: 0, Column.NEXT: 1, Column.SOMEDAY: 2, Column.DONE: 3}


def _sort_key(task: Task) -> tuple[int, int, date, int, int]:
    # Dentro da coluna: prioridade, depois prazo mais próximo (sem prazo por último), depois ordem de entrada.
    due = task.due_date or date.max
    return (_COLUMN_ORDER[task.column], _PRIORITY_ORDER[task.priority], due, task.position, task.id)


@dataclass(frozen=True, slots=True)
class TaskBoard:
    tasks: tuple[Task, ...]
    today: date
    projects: tuple[ProjectSummary, ...]
    overdue: int
    wip_limit: int

    def due_state(self, task: Task) -> DueState | None:
        return due_state(task, self.today)


class TaskService:
    """Kanban pessoal: Algum dia → Próximo → Fazendo → Feito, com projetos, prazos e limite de foco."""

    def __init__(self, repo: TaskRepository, clock: Clock, wip_limit: int = 3, tz: tzinfo = UTC) -> None:
        self._repo = repo
        self._clock = clock
        self.wip_limit = wip_limit
        self._tz = tz

    def today(self) -> date:
        """'Hoje' no fuso da casa — não no do servidor (UTC)."""
        return self._clock.now().astimezone(self._tz).date()

    def list(self, column: Column | None = None, project: str | None = None) -> list[Task]:
        return sorted(self._repo.list(column, clean_project(project)), key=_sort_key)

    def board(self, column: Column | None = None, project: str | None = None) -> TaskBoard:
        today = self.today()
        everything = self._repo.list()
        open_tasks = [t for t in everything if t.column is not Column.DONE]
        names = sorted({t.project for t in everything if t.project}, key=str.casefold)
        projects = tuple(
            ProjectSummary(
                name=name,
                open_tasks=sum(1 for t in open_tasks if t.project == name),
                overdue=sum(1 for t in open_tasks if t.project == name and due_state(t, today) is DueState.OVERDUE),
            )
            for name in names
        )
        return TaskBoard(
            tasks=tuple(self.list(column, project)),
            today=today,
            projects=projects,
            overdue=sum(1 for t in open_tasks if due_state(t, today) is DueState.OVERDUE),
            wip_limit=self.wip_limit,
        )

    def get(self, task_id: int) -> Task:
        return self._repo.get(task_id)

    def create(self, draft: TaskDraft) -> Task:
        clean = TaskDraft(
            title=clean_title(draft.title),
            notes=clean_notes(draft.notes),
            column=draft.column,
            priority=draft.priority,
            project=clean_project(draft.project),
            due_date=validate_due_date(draft.due_date, self.today()),
        )
        ensure_wip_capacity(clean.column, self._repo.count(Column.DOING), self.wip_limit)
        position = self._repo.max_position(clean.column) + 1
        return self._repo.add(clean, position, self._clock.now())

    def update(self, task_id: int, patch: TaskPatch) -> Task:
        task = self._repo.get(task_id)
        updated = replace(
            task,
            title=clean_title(patch.title) if patch.title is not None else task.title,
            notes=clean_notes(patch.notes) if patch.notes is not None else task.notes,
            priority=patch.priority if patch.priority is not None else task.priority,
            project=task.project if patch.project is UNSET else clean_project(patch.project),
            due_date=task.due_date if patch.due_date is UNSET else validate_due_date(patch.due_date, self.today()),
            updated_at=self._clock.now(),
        )
        return self._repo.save(updated)

    def move(self, task_id: int, column: Column) -> Task:
        task = self._repo.get(task_id)
        if task.column is column:
            return task
        ensure_wip_capacity(column, self._repo.count(Column.DOING), self.wip_limit)
        now = self._clock.now()
        moved = replace(
            task,
            column=column,
            position=self._repo.max_position(column) + 1,
            updated_at=now,
            completed_at=now if column is Column.DONE else None,
        )
        return self._repo.save(moved)

    def delete(self, task_id: int) -> None:
        self._repo.get(task_id)  # garante 404 coerente se não existir
        self._repo.delete(task_id)
