"""Dependências de autenticação/autorização das rotas."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request

from ..bootstrap import Container
from ..domain.auth import Principal, Scope
from ..domain.errors import AuthenticationFailedError, PermissionDeniedError, SessionLockedError

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def get_container(request: Request) -> Container:
    container: Container = request.app.state.container
    return container


ContainerDep = Annotated[Container, Depends(get_container)]


def cookie_name(container: Container) -> str:
    # O prefixo __Host- faz o navegador exigir HTTPS, Path=/ e nenhum Domain: o cookie
    # não pode ser sobrescrito por outro host da rede.
    return "__Host-charles" if container.settings.server.secure_cookies else "charles_session"


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "desconhecido"


def verify_origin(request: Request, container: Container) -> None:
    """Proteção CSRF: requisições que alteram estado precisam vir do próprio painel."""
    origin = request.headers.get("origin")
    if origin is not None:
        if origin in container.settings.server.allowed_origins:
            return
        raise PermissionDeniedError("Origem da requisição não permitida.")
    if request.headers.get("sec-fetch-site") == "same-origin":
        return
    raise PermissionDeniedError("Requisição sem origem identificável foi recusada.")


def _bearer(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    scheme, _, value = header.partition(" ")
    if scheme.lower() == "bearer" and value.strip():
        return value.strip()
    return None


def current_principal(request: Request, container: ContainerDep) -> Principal:
    token = _bearer(request)
    if token is not None:
        # Token de API não depende de cookie, então não há risco de CSRF.
        return container.auth.authenticate_token(token, client_ip(request))
    cookie = request.cookies.get(cookie_name(container))
    if not cookie:
        raise AuthenticationFailedError("Faça login para continuar.")
    principal = container.auth.authenticate_session(cookie)
    if request.method not in SAFE_METHODS:
        verify_origin(request, container)
    return principal


PrincipalDep = Annotated[Principal, Depends(current_principal)]


def session_principal(principal: PrincipalDep) -> Principal:
    if principal.session_id is None:
        raise PermissionDeniedError("Disponível apenas para sessões de usuário.")
    return principal


SessionDep = Annotated[Principal, Depends(session_principal)]


def actor_name(principal: Principal, container: Container) -> str:
    """Quem aparece no histórico: o usuário do painel ou o nome do token (ex.: token:claude-mcp).
    Vem da autenticação, nunca do corpo da requisição: um agente não consegue se passar por outro."""
    return container.auth.describe(principal)[0]


def require(scope: Scope) -> Callable[[Principal], Principal]:
    def dependency(principal: PrincipalDep) -> Principal:
        if principal.has(scope):
            return principal
        if principal.locked:
            raise SessionLockedError("Painel bloqueado. Desbloqueie com o PIN.")
        raise PermissionDeniedError("Sem permissão para esta ação.")

    return dependency
