"""Workspace: projetos, registros, indicadores e o resumo para "continuar de onde parei".

O resumo (briefing) é o que o Claude lê antes de trabalhar num projeto: curto, só daquele projeto
e com o que importa agora — em vez de todo o histórico (economiza tokens e não mistura projetos)."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date

from ..domain.projects import (
    CONTEXT_MAX,
    DESCRIPTION_MAX,
    ENTRY_BODY_MAX,
    ENTRY_TITLE_MAX,
    OBJECTIVES_MAX,
    REPO_URL_MAX,
    UNSET,
    Activity,
    Entry,
    EntryDraft,
    EntryKind,
    EntryPatch,
    EntryStatus,
    Progress,
    Project,
    ProjectDraft,
    ProjectPatch,
    ProjectStatus,
    clean_actor,
    clean_line,
    clean_project_name,
    clean_text,
    clean_url,
    ensure_accepts_work,
    validate_entry_date,
)
from ..domain.tasks import Column, DueState, Task, due_state
from .ports import ActivityLog, Clock, EntryRepository, ProjectRepository
from .tasks import TaskService, subtask_counts

_EMPTY_PROGRESS = Progress(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, None)
_OPEN = frozenset({EntryStatus.OPEN, EntryStatus.ACTIVE})
_STATUS_ACTION = {
    ProjectStatus.ACTIVE: "project_activated",
    ProjectStatus.PAUSED: "project_paused",
    ProjectStatus.DONE: "project_done",
    ProjectStatus.ARCHIVED: "project_archived",
}
# Ordem de exibição na lista: o que está vivo primeiro.
_STATUS_ORDER = {ProjectStatus.ACTIVE: 0, ProjectStatus.PAUSED: 1, ProjectStatus.DONE: 2, ProjectStatus.ARCHIVED: 3}


@dataclass(frozen=True, slots=True)
class ProjectView:
    project: Project
    progress: Progress


@dataclass(frozen=True, slots=True)
class ProjectDetail:
    project: Project
    progress: Progress
    today: date
    tasks: tuple[Task, ...]  # tarefas principais
    subtasks: dict[int, tuple[Task, ...]]  # por tarefa principal
    entry_counts: dict[EntryKind, int]
    activity: tuple[Activity, ...]


@dataclass(frozen=True, slots=True)
class ProjectBriefing:
    project: Project
    progress: Progress
    today: date
    doing: tuple[Task, ...]
    next_up: tuple[Task, ...]
    overdue: tuple[Task, ...]
    subtasks: dict[int, tuple[int, int]]
    open_issues: tuple[Entry, ...]
    decisions: tuple[Entry, ...]
    lab: tuple[Entry, ...]  # hipóteses e experimentos em aberto
    milestones: tuple[Entry, ...]  # etapas ainda não concluídas
    activity: tuple[Activity, ...]


class WorkspaceService:
    def __init__(
        self,
        projects: ProjectRepository,
        entries: EntryRepository,
        activity: ActivityLog,
        tasks: TaskService,
        clock: Clock,
    ) -> None:
        self._projects = projects
        self._entries = entries
        self._activity = activity
        self._tasks = tasks
        self._clock = clock

    def today(self) -> date:
        return self._tasks.today()

    # ------------------------------------------------------------------ projetos
    def projects(self, include_archived: bool = False) -> list[ProjectView]:
        progress = self._projects.progress(self._tasks.today())
        views = [ProjectView(p, progress.get(p.id, _EMPTY_PROGRESS)) for p in self._projects.list(include_archived)]
        # Ativos primeiro; dentro do grupo, o que teve atividade mais recente (ou foi criado por último).
        return sorted(
            views,
            key=lambda v: (
                _STATUS_ORDER[v.project.status],
                -(v.progress.last_activity_at or v.project.updated_at).timestamp(),
            ),
        )

    def get(self, project_id: int) -> Project:
        return self._projects.get(project_id)

    def find(self, name: str) -> Project | None:
        return self._projects.find(name)

    def create(self, draft: ProjectDraft, actor: str) -> Project:
        clean = ProjectDraft(
            name=clean_project_name(draft.name),
            description=clean_text(draft.description, DESCRIPTION_MAX, "Descrição"),
            objectives=clean_text(draft.objectives, OBJECTIVES_MAX, "Objetivos"),
            context=clean_text(draft.context, CONTEXT_MAX, "Contexto"),
            repo_url=clean_url(draft.repo_url, REPO_URL_MAX),
        )
        project = self._projects.create(clean, self._clock.now())
        self._activity.record(project.id, self._clock.now(), clean_actor(actor), "project_created", project.name)
        return project

    def update(self, project_id: int, patch: ProjectPatch, actor: str) -> Project:
        current = self._projects.get(project_id)
        updated = replace(
            current,
            name=clean_project_name(patch.name) if patch.name is not None else current.name,
            description=(
                clean_text(patch.description, DESCRIPTION_MAX, "Descrição")
                if patch.description is not None
                else current.description
            ),
            objectives=(
                clean_text(patch.objectives, OBJECTIVES_MAX, "Objetivos")
                if patch.objectives is not None
                else current.objectives
            ),
            context=clean_text(patch.context, CONTEXT_MAX, "Contexto")
            if patch.context is not None
            else current.context,
            status=patch.status if patch.status is not None else current.status,
            repo_url=current.repo_url if patch.repo_url is UNSET else clean_url(patch.repo_url, REPO_URL_MAX),
            updated_at=self._clock.now(),
        )
        if updated == replace(current, updated_at=updated.updated_at):
            return current  # nada mudou: não grava nem polui o histórico
        saved = self._projects.save(updated)
        who = clean_actor(actor)
        if saved.status is not current.status:
            self._activity.record(saved.id, saved.updated_at, who, _STATUS_ACTION[saved.status], saved.name)
        if saved.name != current.name:
            self._activity.record(saved.id, saved.updated_at, who, "project_renamed", f"{current.name} → {saved.name}")
        changed = [
            label
            for label, before, after in [
                ("descrição", current.description, saved.description),
                ("objetivos", current.objectives, saved.objectives),
                ("contexto", current.context, saved.context),
                ("repositório", current.repo_url, saved.repo_url),
            ]
            if before != after
        ]
        if changed:
            self._activity.record(saved.id, saved.updated_at, who, "project_updated", ", ".join(changed))
        return saved

    def progress(self, project_id: int) -> Progress:
        return self._projects.progress(self._tasks.today()).get(project_id, _EMPTY_PROGRESS)

    def detail(self, project_id: int) -> ProjectDetail:
        project = self._projects.get(project_id)
        everything = self._tasks.list(project=project.name)
        children: dict[int, list[Task]] = {}
        for t in everything:
            if t.parent_id is not None:
                children.setdefault(t.parent_id, []).append(t)
        return ProjectDetail(
            project=project,
            progress=self.progress(project_id),
            today=self._tasks.today(),
            tasks=tuple(t for t in everything if not t.is_subtask),
            subtasks={pid: tuple(sorted(ts, key=lambda t: (t.position, t.id))) for pid, ts in children.items()},
            entry_counts=self._entries.counts(project_id),
            activity=tuple(self._activity.recent(project_id, 15)),
        )

    def briefing(self, project_id: int) -> ProjectBriefing:
        """'Continuar de onde parei': o essencial do projeto, com limites fixos de tamanho."""
        project = self._projects.get(project_id)
        today = self._tasks.today()
        everything = self._tasks.list(project=project.name)
        main = [t for t in everything if not t.is_subtask]
        milestones = self._entries.list(project_id, frozenset({EntryKind.MILESTONE}), _OPEN, 50)
        milestones.sort(key=lambda e: (e.happens_on or date.max, e.id))
        return ProjectBriefing(
            project=project,
            progress=self.progress(project_id),
            today=today,
            doing=tuple(t for t in main if t.column is Column.DOING)[:10],
            next_up=tuple(t for t in main if t.column is Column.NEXT)[:10],
            overdue=tuple(t for t in main if due_state(t, today) is DueState.OVERDUE)[:10],
            subtasks=subtask_counts(everything),
            open_issues=tuple(self._entries.list(project_id, frozenset({EntryKind.ISSUE}), _OPEN, 10)),
            decisions=tuple(self._entries.list(project_id, frozenset({EntryKind.DECISION}), None, 5)),
            lab=tuple(
                self._entries.list(project_id, frozenset({EntryKind.HYPOTHESIS, EntryKind.EXPERIMENT}), _OPEN, 10)
            ),
            milestones=tuple(milestones[:8]),
            activity=tuple(self._activity.recent(project_id, 8)),
        )

    def activity(self, project_id: int, limit: int = 50) -> list[Activity]:
        self._projects.get(project_id)  # 404 coerente
        return self._activity.recent(project_id, limit)

    # ------------------------------------------------------------------ registros
    def entries(
        self,
        project_id: int,
        kind: EntryKind | None = None,
        status: EntryStatus | None = None,
        limit: int = 200,
    ) -> list[Entry]:
        self._projects.get(project_id)
        return self._entries.list(
            project_id,
            frozenset({kind}) if kind else None,
            frozenset({status}) if status else None,
            limit,
        )

    def entry(self, entry_id: int) -> Entry:
        return self._entries.get(entry_id)

    def add_entry(self, project_id: int, draft: EntryDraft, actor: str) -> Entry:
        ensure_accepts_work(self._projects.get(project_id))  # mensagem clara; a transação confere de novo
        clean = EntryDraft(
            kind=draft.kind,
            title=clean_line(draft.title, ENTRY_TITLE_MAX, "O título do registro"),
            body=clean_text(draft.body, ENTRY_BODY_MAX, "Texto do registro"),
            status=draft.status,
            url=clean_url(draft.url),
            happens_on=validate_entry_date(draft.happens_on, self._tasks.today()),
            parent_id=draft.parent_id,
        )
        who = clean_actor(actor)
        entry = self._entries.add(project_id, clean, who, self._clock.now())
        self._activity.record(project_id, entry.created_at, who, f"{entry.kind.value}_added", entry.title)
        return entry

    def update_entry(self, entry_id: int, patch: EntryPatch, actor: str) -> Entry:
        current = self._entries.get(entry_id)
        updated = replace(
            current,
            title=(
                clean_line(patch.title, ENTRY_TITLE_MAX, "O título do registro")
                if patch.title is not None
                else current.title
            ),
            body=clean_text(patch.body, ENTRY_BODY_MAX, "Texto do registro")
            if patch.body is not None
            else current.body,
            status=patch.status if patch.status is not None else current.status,
            url=current.url if patch.url is UNSET else clean_url(patch.url),
            happens_on=(
                current.happens_on
                if patch.happens_on is UNSET
                else validate_entry_date(patch.happens_on, self._tasks.today())
            ),
            updated_at=self._clock.now(),
        )
        saved = self._entries.save(updated)
        detail = saved.title if saved.status is current.status else f"{saved.title} → {saved.status.value}"
        self._activity.record(
            saved.project_id, saved.updated_at, clean_actor(actor), f"{saved.kind.value}_updated", detail
        )
        return saved

    def delete_entry(self, entry_id: int, actor: str) -> None:
        entry = self._entries.get(entry_id)
        self._entries.delete(entry_id)
        self._activity.record(
            entry.project_id, self._clock.now(), clean_actor(actor), f"{entry.kind.value}_deleted", entry.title
        )
