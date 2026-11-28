"""Preferências do painel. Ler: qualquer janela (até a bloqueada precisa saber o tema e a edição).
Gravar: só sessão do painel desbloqueada."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path

from ..domain.auth import Principal, Scope
from ..domain.errors import PermissionDeniedError, SessionLockedError
from .deps import ContainerDep, require
from .schemas import PreferenciaRequest

StatusRead = Annotated[Principal, Depends(require(Scope.STATUS_READ))]
Chave = Annotated[str, Path(min_length=1, max_length=40, pattern=r"^[a-z][a-z_]{0,39}$")]

preferencias_router = APIRouter(prefix="/api/v1", tags=["preferencias"])


def _usuario(principal: Principal, container: ContainerDep) -> str | None:
    if principal.session_id is None:
        return None  # tokens veem só os padrões
    return container.auth.describe(principal)[0]


def _gravador(principal: Principal, container: ContainerDep) -> str:
    if principal.session_id is None:
        raise PermissionDeniedError("Preferências só pelo painel.")
    if principal.locked:
        raise SessionLockedError("Painel bloqueado. Desbloqueie com o PIN.")
    return container.auth.describe(principal)[0]


@preferencias_router.get("/preferencias")
def ler(principal: StatusRead, container: ContainerDep) -> dict[str, Any]:
    return container.preferencias.todas(_usuario(principal, container))


@preferencias_router.put("/preferencias/{chave}")
def gravar(chave: Chave, body: PreferenciaRequest, principal: StatusRead, container: ContainerDep) -> dict[str, Any]:
    return container.preferencias.gravar(_gravador(principal, container), chave, body.valor)


@preferencias_router.delete("/preferencias/{chave}")
def restaurar(chave: Chave, principal: StatusRead, container: ContainerDep) -> dict[str, Any]:
    return container.preferencias.restaurar(_gravador(principal, container), chave)
