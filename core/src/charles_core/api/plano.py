"""Plano de passos de um agente: o do agente (TodoWrite) e a camada "plano do Daniel".

Ler: agentes:read. Escrever: agentes:decide (só sessão do painel desbloqueada; nenhum token tem),
sem PIN — é o mesmo que mandar uma mensagem ao agente (matriz 6.7)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path

from ..application.plano import Planos
from ..domain.agentes import Passo
from ..domain.auth import Principal, Scope
from .deps import ContainerDep, require
from .presenters import iso
from .schemas import PlanoRequest

AgentesRead = Annotated[Principal, Depends(require(Scope.AGENTES_READ))]
AgentesDecide = Annotated[Principal, Depends(require(Scope.AGENTES_DECIDE))]
Nome = Annotated[str, Path(min_length=1, max_length=40, pattern=r"^[a-z0-9][a-z0-9._-]{0,39}$")]

plano_router = APIRouter(prefix="/api/v1", tags=["plano"])


@plano_router.get("/agentes/{nome}/plano")
def ler(nome: Nome, _: AgentesRead, container: ContainerDep) -> dict[str, Any]:
    return _planos(container.plano.ler(nome))


@plano_router.put("/agentes/{nome}/plano")
def editar(nome: Nome, body: PlanoRequest, principal: AgentesDecide, container: ContainerDep) -> dict[str, Any]:
    quem = container.auth.describe(principal)[0]
    return _planos(container.plano.editar(nome, body.passos, quem))


@plano_router.delete("/agentes/{nome}/plano")
def limpar(nome: Nome, principal: AgentesDecide, container: ContainerDep) -> dict[str, Any]:
    quem = container.auth.describe(principal)[0]
    return _planos(container.plano.limpar(nome, quem))


def _passo(p: Passo) -> dict[str, str]:
    return {"texto": p.texto, "estado": p.estado.value, "origem": p.origem.value}


def _planos(p: Planos) -> dict[str, Any]:
    return {
        "agente": [_passo(x) for x in p.agente],
        "daniel": None
        if p.daniel is None
        else {"passos": [_passo(x) for x in p.daniel.passos], "por": p.daniel.por, "em": iso(p.daniel.em)},
    }
