from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status

from ..application.auth import IssuedSession
from ..bootstrap import Container
from ..domain.auth import Principal, Scope, SessionKind
from ..domain.errors import AuthenticationFailedError
from ..domain.tasks import UNSET, Column, TaskDraft, TaskPatch
from . import presenters
from .deps import (
    ContainerDep,
    PrincipalDep,
    SessionDep,
    actor_name,
    client_ip,
    cookie_name,
    require,
    verify_origin,
)
from .schemas import (
    LoginRequest,
    TaskCreateRequest,
    TaskMoveRequest,
    TaskUpdateRequest,
    TotpRequest,
    UnlockRequest,
)

StatusRead = Annotated[Principal, Depends(require(Scope.STATUS_READ))]
NetworkRead = Annotated[Principal, Depends(require(Scope.NETWORK_READ))]
TasksRead = Annotated[Principal, Depends(require(Scope.TASKS_READ))]
TasksWrite = Annotated[Principal, Depends(require(Scope.TASKS_WRITE))]
TaskId = Annotated[int, Path(ge=1, le=2**31)]

OK = {"status": "ok"}


# ------------------------------------------------------------------ auth
auth_router = APIRouter(prefix="/api/v1/auth", tags=["autenticação"])


def _set_session_cookie(response: Response, container: Container, issued: IssuedSession) -> None:
    session = issued.session
    # Painel fixo (kiosk) mantém o login após reiniciar; no navegador comum o cookie some ao fechar.
    max_age = (
        int((session.expires_at - session.created_at).total_seconds()) if session.kind is SessionKind.KIOSK else None
    )
    response.set_cookie(
        cookie_name(container),
        issued.token,
        max_age=max_age,
        path="/",
        secure=container.settings.server.secure_cookies,
        httponly=True,
        samesite="strict",
    )


@auth_router.post("/login")
def login(body: LoginRequest, request: Request, response: Response, container: ContainerDep) -> dict[str, Any]:
    verify_origin(request, container)
    outcome = container.auth.login(
        body.username, body.password, client_ip(request), request.headers.get("user-agent", ""), body.kiosk
    )
    if outcome.totp_challenge:
        return {"status": "totp_required", "challenge": outcome.totp_challenge}
    if outcome.session is None:  # pragma: no cover - login sempre retorna um dos dois
        raise AuthenticationFailedError("Falha no login.")
    _set_session_cookie(response, container, outcome.session)
    return OK


@auth_router.post("/totp")
def totp(body: TotpRequest, request: Request, response: Response, container: ContainerDep) -> dict[str, Any]:
    verify_origin(request, container)
    issued = container.auth.complete_totp(
        body.challenge, body.code, client_ip(request), request.headers.get("user-agent", "")
    )
    _set_session_cookie(response, container, issued)
    return OK


@auth_router.post("/logout")
def logout(principal: SessionDep, response: Response, container: ContainerDep) -> dict[str, Any]:
    if principal.session_id:
        container.auth.logout(principal.session_id)
    response.delete_cookie(
        cookie_name(container),
        path="/",
        secure=container.settings.server.secure_cookies,
        httponly=True,
        samesite="strict",
    )
    return OK


@auth_router.get("/me")
def me(principal: PrincipalDep, container: ContainerDep) -> dict[str, Any]:
    subject, session = container.auth.describe(principal)
    settings = container.auth.settings
    return {
        "subject": subject,
        "kind": session.kind.value if session else "token",
        "locked": principal.locked,
        "scopes": sorted(s.value for s in principal.scopes),
        "has_pin": container.auth.has_pin(principal),
        "idle_lock_seconds": int(settings.idle_lock.total_seconds()) if settings.idle_lock else 0,
        "expires_at": presenters.iso(session.expires_at) if session else None,
        "demo": container.demo,
    }


@auth_router.post("/lock")
def lock(principal: SessionDep, container: ContainerDep) -> dict[str, Any]:
    if principal.session_id:
        container.auth.lock(principal.session_id)
    return OK


@auth_router.post("/unlock")
def unlock(body: UnlockRequest, principal: SessionDep, request: Request, container: ContainerDep) -> dict[str, Any]:
    if principal.session_id:
        container.auth.unlock(principal.session_id, body.secret, client_ip(request))
    return OK


@auth_router.post("/activity", status_code=status.HTTP_204_NO_CONTENT)
def activity(principal: SessionDep, container: ContainerDep) -> Response:
    if principal.session_id and not principal.locked:
        container.auth.register_activity(principal.session_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --------------------------------------------------------------- painéis
status_router = APIRouter(prefix="/api/v1", tags=["painel"])


@status_router.get("/overview")
async def overview(_: StatusRead, container: ContainerDep) -> dict[str, Any]:
    thresholds = container.settings.thresholds.model_dump()
    return presenters.overview(await container.monitoring.overview(), container.demo, thresholds)


@status_router.get("/nodes/{name}/history")
async def node_history(
    name: Annotated[str, Path(pattern=r"^[a-z][a-z0-9-]{0,30}$")],
    _: StatusRead,
    container: ContainerDep,
    hours: Annotated[int, Query(ge=1, le=168)] = 24,
) -> dict[str, Any]:
    info = container.monitoring.node(name)
    return presenters.history(await container.monitoring.history(name, hours), info.label)


@status_router.get("/internet")
async def internet(
    _: StatusRead,
    container: ContainerDep,
    hours: Annotated[int, Query(ge=1, le=168)] = 24,
) -> dict[str, Any]:
    return presenters.internet(await container.internet.report(hours))


@status_router.get("/network")
async def network(_: NetworkRead, container: ContainerDep) -> dict[str, Any]:
    return presenters.network(await container.network.picture())


@status_router.get("/storage")
async def storage(_: StatusRead, container: ContainerDep) -> dict[str, Any]:
    return presenters.storage(await container.storage.summary())


# --------------------------------------------------------------- serviços
ServicesRestart = Annotated[Principal, Depends(require(Scope.SERVICES_RESTART))]


@status_router.get("/services")
async def list_services(_: StatusRead, container: ContainerDep) -> dict[str, Any]:
    return presenters.services(await container.services.statuses(), container.services.enabled)


@status_router.post("/services/{key}/restart", status_code=status.HTTP_202_ACCEPTED)
async def restart_service(
    key: Annotated[str, Path(pattern=r"^[a-z]{1,20}$")],
    principal: ServicesRestart,
    request: Request,
    container: ContainerDep,
) -> dict[str, Any]:
    result = await container.services.restart(key, principal, client_ip(request))
    # "accepted": o systemd aceitou; "scheduled": o próprio Core, que reinicia logo após responder.
    return {"status": result.outcome.value, "service": result.service.key, "message": result.message}


# ---------------------------------------------------------------- tarefas
tasks_router = APIRouter(prefix="/api/v1/tasks", tags=["tarefas"])


@tasks_router.get("")
def list_tasks(
    _: TasksRead,
    container: ContainerDep,
    column: Column | None = None,
    project: Annotated[str | None, Query(max_length=60)] = None,
) -> dict[str, Any]:
    return presenters.board(container.tasks.board(column, project))


@tasks_router.post("", status_code=status.HTTP_201_CREATED)
def create_task(body: TaskCreateRequest, principal: TasksWrite, container: ContainerDep) -> dict[str, Any]:
    task = container.tasks.create(
        TaskDraft(
            title=body.title,
            notes=body.notes,
            column=body.column,
            priority=body.priority,
            project=body.project,
            due_date=body.due_date,
            parent_id=body.parent_id,
        ),
        actor_name(principal, container),
    )
    return presenters.task(task, container.tasks.today())


@tasks_router.patch("/{task_id}")
def update_task(
    task_id: TaskId, body: TaskUpdateRequest, principal: TasksWrite, container: ContainerDep
) -> dict[str, Any]:
    sent = body.model_fields_set  # distingue "não enviado" (não mexe) de null (apaga)
    patch = TaskPatch(
        title=body.title,
        notes=body.notes,
        priority=body.priority,
        project=body.project if "project" in sent else UNSET,
        due_date=body.due_date if "due_date" in sent else UNSET,
    )
    return presenters.task(
        container.tasks.update(task_id, patch, actor_name(principal, container)), container.tasks.today()
    )


@tasks_router.post("/{task_id}/move")
def move_task(task_id: TaskId, body: TaskMoveRequest, principal: TasksWrite, container: ContainerDep) -> dict[str, Any]:
    task = container.tasks.move(task_id, body.column, actor_name(principal, container))
    return presenters.task(task, container.tasks.today())


@tasks_router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: TaskId, principal: TasksWrite, container: ContainerDep) -> Response:
    container.tasks.delete(task_id, actor_name(principal, container))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --------------------------------------------- interno (forward_auth do Caddy)
internal_router = APIRouter(include_in_schema=False)


@internal_router.get("/internal/auth/terminal")
def terminal_auth(request: Request, container: ContainerDep) -> Response:
    """O Caddy pergunta aqui antes de liberar cada acesso ao terminal (inclusive o WebSocket)."""
    cookie = request.cookies.get(cookie_name(container))
    if not cookie:
        return Response(status_code=status.HTTP_401_UNAUTHORIZED)
    try:
        principal = container.auth.authenticate_session(cookie)
    except AuthenticationFailedError:
        return Response(status_code=status.HTTP_401_UNAUTHORIZED)
    if not principal.has(Scope.TERMINAL):
        return Response(status_code=status.HTTP_403_FORBIDDEN)
    origin = request.headers.get("origin")
    if origin is not None and origin not in container.settings.server.allowed_origins:
        # Impede que outro site abra o WebSocket do terminal usando seu login (CSWSH).
        return Response(status_code=status.HTTP_403_FORBIDDEN)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@internal_router.get("/healthz")
def healthz() -> dict[str, str]:
    return OK
