from __future__ import annotations

from dataclasses import replace

from ..domain.tasks import (
    Column,
    Priority,
    Task,
    TaskDraft,
    TaskPatch,
    clean_notes,
    clean_title,
    ensure_wip_capacity,
)
from .ports import Clock, TaskRepository

_PRIORITY_ORDER = {Priority.URGENT: 0, Priority.HIGH: 1, Priority.NORMAL: 2, Priority.LOW: 3}
_COLUMN_ORDER = {Column.DOING: 0, Column.NEXT: 1, Column.SOMEDAY: 2, Column.DONE: 3}


def _sort_key(task: Task) -> tuple[int, int, int, int]:
    return (_COLUMN_ORDER[task.column], _PRIORITY_ORDER[task.priority], task.position, task.id)


class TaskService:
    """Kanban pessoal: Algum dia → Próximo → Fazendo → Feito, com limite de foco em 'Fazendo'."""

    def __init__(self, repo: TaskRepository, clock: Clock, wip_limit: int = 3) -> None:
        self._repo = repo
        self._clock = clock
        self.wip_limit = wip_limit

    def list(self, column: Column | None = None) -> list[Task]:
        return sorted(self._repo.list(column), key=_sort_key)

    def get(self, task_id: int) -> Task:
        return self._repo.get(task_id)

    def create(self, draft: TaskDraft) -> Task:
        clean = TaskDraft(
            title=clean_title(draft.title),
            notes=clean_notes(draft.notes),
            column=draft.column,
            priority=draft.priority,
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
