"""Rotas do Workspace: projetos, registros, atividade e o resumo "continuar de onde parei".

Permissões: ler exige projects:read; criar/editar exige projects:write. Apagar um registro só por
uma pessoa logada no painel (sessão) — nunca por token, nem com projects:write: um agente enganado
por um texto malicioso não consegue apagar o conhecimento do projeto. Projetos não são apagados
(arquivar é reversível)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, Response, status

from ..domain.auth import Principal, Scope
from ..domain.errors import PermissionDeniedError
from ..domain.projects import (
    UNSET,
    EntryDraft,
    EntryKind,
    EntryPatch,
    EntryStatus,
    ProjectDraft,
    ProjectPatch,
)
from . import presenters
from .deps import ContainerDep, actor_name, require
from .schemas import EntryCreateRequest, EntryUpdateRequest, ProjectCreateRequest, ProjectUpdateRequest

ProjectsRead = Annotated[Principal, Depends(require(Scope.PROJECTS_READ))]
ProjectsWrite = Annotated[Principal, Depends(require(Scope.PROJECTS_WRITE))]
TasksRead = Annotated[Principal, Depends(require(Scope.TASKS_READ))]
ProjectId = Annotated[int, Path(ge=1, le=2**31)]
EntryId = Annotated[int, Path(ge=1, le=2**31)]
TaskId = Annotated[int, Path(ge=1, le=2**31)]

router = APIRouter(prefix="/api/v1", tags=["workspace"])


# ------------------------------------------------------------------ projetos
@router.get("/projects")
def list_projects(_: ProjectsRead, container: ContainerDep, include_archived: bool = False) -> dict[str, Any]:
    return {
        "today": container.workspace.today().isoformat(),
        "projects": [presenters.project_view(v) for v in container.workspace.projects(include_archived)],
        "entry_kinds": presenters.entry_kinds(),
    }


@router.post("/projects", status_code=status.HTTP_201_CREATED)
def create_project(body: ProjectCreateRequest, principal: ProjectsWrite, container: ContainerDep) -> dict[str, Any]:
    project = container.workspace.create(
        ProjectDraft(
            name=body.name,
            description=body.description,
            objectives=body.objectives,
            context=body.context,
            repo_url=body.repo_url,
        ),
        actor_name(principal, container),
    )
    return presenters.project(project)


@router.get("/projects/{project_id}")
def get_project(project_id: ProjectId, _: ProjectsRead, container: ContainerDep) -> dict[str, Any]:
    return presenters.project_detail(container.workspace.detail(project_id))


@router.patch("/projects/{project_id}")
def update_project(
    project_id: ProjectId, body: ProjectUpdateRequest, principal: ProjectsWrite, container: ContainerDep
) -> dict[str, Any]:
    patch = ProjectPatch(
        name=body.name,
        description=body.description,
        objectives=body.objectives,
        context=body.context,
        status=body.status,
        repo_url=body.repo_url if "repo_url" in body.model_fields_set else UNSET,
    )
    return presenters.project(container.workspace.update(project_id, patch, actor_name(principal, container)))


@router.get("/projects/{project_id}/resume")
def project_resume(project_id: ProjectId, _: ProjectsRead, container: ContainerDep) -> dict[str, Any]:
    return presenters.briefing(container.workspace.briefing(project_id))


@router.get("/projects/{project_id}/activity")
def project_activity(
    project_id: ProjectId,
    _: ProjectsRead,
    container: ContainerDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict[str, Any]:
    return {"activity": [presenters.activity(a) for a in container.workspace.activity(project_id, limit)]}


# ------------------------------------------------------------------ registros
@router.get("/projects/{project_id}/entries")
def list_entries(
    project_id: ProjectId,
    _: ProjectsRead,
    container: ContainerDep,
    kind: EntryKind | None = None,
    status_: Annotated[EntryStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> dict[str, Any]:
    entries = container.workspace.entries(project_id, kind, status_, limit)
    return {"entries": [presenters.entry(e) for e in entries]}


@router.post("/projects/{project_id}/entries", status_code=status.HTTP_201_CREATED)
def create_entry(
    project_id: ProjectId, body: EntryCreateRequest, principal: ProjectsWrite, container: ContainerDep
) -> dict[str, Any]:
    draft = EntryDraft(
        kind=body.kind,
        title=body.title,
        body=body.body,
        status=body.status,
        url=body.url,
        happens_on=body.happens_on,
        parent_id=body.parent_id,
    )
    return presenters.entry(container.workspace.add_entry(project_id, draft, actor_name(principal, container)))


@router.get("/entries/{entry_id}")
def get_entry(entry_id: EntryId, _: ProjectsRead, container: ContainerDep) -> dict[str, Any]:
    return presenters.entry(container.workspace.entry(entry_id))


@router.patch("/entries/{entry_id}")
def update_entry(
    entry_id: EntryId, body: EntryUpdateRequest, principal: ProjectsWrite, container: ContainerDep
) -> dict[str, Any]:
    sent = body.model_fields_set
    patch = EntryPatch(
        title=body.title,
        body=body.body,
        status=body.status,
        url=body.url if "url" in sent else UNSET,
        happens_on=body.happens_on if "happens_on" in sent else UNSET,
    )
    return presenters.entry(container.workspace.update_entry(entry_id, patch, actor_name(principal, container)))


@router.delete("/entries/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_entry(entry_id: EntryId, principal: ProjectsWrite, container: ContainerDep) -> Response:
    if principal.session_id is None:
        raise PermissionDeniedError("Apagar registros só pelo painel, por uma pessoa (tokens não apagam).")
    container.workspace.delete_entry(entry_id, actor_name(principal, container))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------- subtarefas
@router.get("/tasks/{task_id}")
def get_task(task_id: TaskId, _: TasksRead, container: ContainerDep) -> dict[str, Any]:
    task = container.tasks.get(task_id)
    return presenters.task_with_subtasks(task, container.tasks.subtasks(task_id), container.tasks.today())
