from __future__ import annotations

import builtins
from dataclasses import dataclass, field, replace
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
    validate_due_date,
)
from .ports import ActivityLog, Clock, ProjectRepository, TaskRepository

_PRIORITY_ORDER = {Priority.URGENT: 0, Priority.HIGH: 1, Priority.NORMAL: 2, Priority.LOW: 3}
_COLUMN_ORDER = {Column.DOING: 0, Column.NEXT: 1, Column.SOMEDAY: 2, Column.DONE: 3}


def _sort_key(task: Task) -> tuple[int, int, date, int, int]:
    # Dentro da coluna: prioridade, depois prazo mais próximo (sem prazo por último), depois ordem de entrada.
    due = task.due_date or date.max
    return (_COLUMN_ORDER[task.column], _PRIORITY_ORDER[task.priority], due, task.position, task.id)


@dataclass(frozen=True, slots=True)
class TaskBoard:
    """O quadro mostra só as tarefas principais; as subtarefas aparecem como contagem (feitas/total)."""

    tasks: tuple[Task, ...]
    today: date
    projects: tuple[ProjectSummary, ...]
    overdue: int
    wip_limit: int
    subtasks: dict[int, tuple[int, int]] = field(default_factory=dict)

    def due_state(self, task: Task) -> DueState | None:
        return due_state(task, self.today)


def subtask_counts(tasks: list[Task]) -> dict[int, tuple[int, int]]:
    counts: dict[int, tuple[int, int]] = {}
    for t in tasks:
        if t.parent_id is not None:
            done, total = counts.get(t.parent_id, (0, 0))
            counts[t.parent_id] = (done + (t.column is Column.DONE), total + 1)
    return counts


class TaskService:
    """Kanban pessoal: Algum dia → Próximo → Fazendo → Feito, com projetos, prazos e limite de foco."""

    def __init__(
        self,
        repo: TaskRepository,
        clock: Clock,
        wip_limit: int = 3,
        tz: tzinfo = UTC,
        activity: ActivityLog | None = None,
        projects: ProjectRepository | None = None,
    ) -> None:
        self._repo = repo
        self._clock = clock
        self.wip_limit = wip_limit
        self._tz = tz
        self._activity = activity
        self._projects = projects

    def _record(self, task: Task, actor: str, action: str, detail: str = "") -> None:
        """Histórico do projeto (só tarefas que têm projeto)."""
        if self._activity is not None and task.project_id is not None:
            self._activity.record(task.project_id, self._clock.now(), actor, action, detail or task.title)

    def today(self) -> date:
        """'Hoje' no fuso da casa — não no do servidor (UTC)."""
        return self._clock.now().astimezone(self._tz).date()

    def list(self, column: Column | None = None, project: str | None = None) -> list[Task]:
        return sorted(self._repo.list(column, clean_project(project)), key=_sort_key)

    def board(self, column: Column | None = None, project: str | None = None) -> TaskBoard:
        today = self.today()
        everything = self._repo.list()
        counts = subtask_counts(everything)
        everything = [t for t in everything if not t.is_subtask]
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
            tasks=tuple(t for t in self.list(column, project) if not t.is_subtask),
            today=today,
            projects=projects,
            overdue=sum(1 for t in open_tasks if due_state(t, today) is DueState.OVERDUE),
            wip_limit=self.wip_limit,
            subtasks=counts,
        )

    def get(self, task_id: int) -> Task:
        return self._repo.get(task_id)

    def subtasks(self, task_id: int) -> builtins.list[Task]:
        return sorted((t for t in self._repo.list() if t.parent_id == task_id), key=lambda t: (t.position, t.id))

    def create(self, draft: TaskDraft, actor: str = "desconhecido") -> Task:
        clean = TaskDraft(
            title=clean_title(draft.title),
            notes=clean_notes(draft.notes),
            column=draft.column,
            priority=draft.priority,
            project=clean_project(draft.project),
            due_date=validate_due_date(draft.due_date, self.today()),
            parent_id=draft.parent_id,
        )
        is_new_project = (
            clean.project is not None and self._projects is not None and self._projects.find(clean.project) is None
        )
        task = self._repo.add(clean, self._clock.now(), self.wip_limit)
        if is_new_project:
            self._record(task, actor, "project_created", f"criado junto com a tarefa '{task.title}'")
        self._record(task, actor, "subtask_created" if task.is_subtask else "task_created")
        return task

    def update(self, task_id: int, patch: TaskPatch, actor: str = "desconhecido") -> Task:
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
        saved = self._repo.save_details(updated)
        self._record(saved, actor, "task_updated")
        return saved

    def move(self, task_id: int, column: Column, actor: str = "desconhecido") -> Task:
        before = self._repo.get(task_id)
        task = self._repo.move(task_id, column, self._clock.now(), self.wip_limit)
        if before.column is not task.column:
            action = "task_done" if task.column is Column.DONE else "task_moved"
            self._record(task, actor, action, f"{task.title} → {task.column.value}")
        return task

    def delete(self, task_id: int, actor: str = "desconhecido") -> None:
        task = self._repo.get(task_id)  # garante 404 coerente se não existir
        self._repo.delete(task_id)
        self._record(task, actor, "task_deleted")
