"""Rotas do PARAR (V3): pausar, retomar, encerrar e pânico; e a consulta rápida do hook de pausa.

As ações exigem o escopo agentes:controle, que só existe em sessão do painel DESBLOQUEADA (nenhum
token recebe). PARAR e pânico não pedem PIN: precisam ser instantâneos. Retomar depois do pânico pede."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, Request

from ..application.controle import EstadoControle, Resultado
from ..domain.auth import Principal, Scope
from ..domain.controle import mensagem_para_o_agente
from ..domain.errors import AuthenticationFailedError, ValidationFailedError
from .deps import ContainerDep, client_ip, require
from .presenters import iso
from .schemas import EncerrarRequest, PararRequest, RetomarRequest

AgentesRead = Annotated[Principal, Depends(require(Scope.AGENTES_READ))]
AgentesReport = Annotated[Principal, Depends(require(Scope.AGENTES_REPORT))]
AgentesControle = Annotated[Principal, Depends(require(Scope.AGENTES_CONTROLE))]
Nome = Annotated[str, Path(min_length=1, max_length=40, pattern=r"^[a-z0-9][a-z0-9._-]{0,39}$")]

controle_router = APIRouter(prefix="/api/v1", tags=["controle"])


@controle_router.get("/agentes/controle")
def consulta_do_hook(
    _: AgentesReport,
    container: ContainerDep,
    agente: Annotated[str, Query(min_length=1, max_length=40)],
) -> dict[str, Any]:
    """O hook de pausa pergunta aqui antes de cada ferramenta. Responde rápido e sem detalhes."""
    v = container.controle.veredito(agente)
    return {
        "pausado": v.pausado,
        "encerrar": v.encerrar,
        "mensagem": mensagem_para_o_agente(v) if v.pausado else None,
    }


@controle_router.get("/agentes/controle/estado")
def estado(_: AgentesRead, container: ContainerDep) -> dict[str, Any]:
    return _estado(container.controle.estado())


@controle_router.post("/agentes/parar-tudo")
def parar_tudo(principal: AgentesControle, container: ContainerDep) -> dict[str, Any]:
    return _resultado(container.controle.parar_tudo(_quem(principal, container)))


@controle_router.post("/agentes/retomar-tudo")
def retomar_tudo(
    body: RetomarRequest, principal: AgentesControle, request: Request, container: ContainerDep
) -> dict[str, Any]:
    confirmado = False
    if container.controle.retomar_exige_pin() or body.segredo is not None:
        if body.segredo is None:
            raise ValidationFailedError("Depois do pânico, retomar exige o PIN.")
        quem = _confirmar(principal, body.segredo, request, container)
        confirmado = True
    else:
        quem = _quem(principal, container)
    return _resultado(container.controle.retomar_tudo(quem, confirmado=confirmado))


@controle_router.post("/agentes/panico")
def panico(principal: AgentesControle, request: Request, container: ContainerDep) -> dict[str, Any]:
    return _resultado(container.controle.panico(_quem(principal, container), client_ip(request)))


@controle_router.post("/agentes/{nome}/parar")
def parar(nome: Nome, body: PararRequest, principal: AgentesControle, container: ContainerDep) -> dict[str, Any]:
    return _resultado(container.controle.parar(nome, _quem(principal, container), body.motivo))


@controle_router.post("/agentes/{nome}/retomar")
def retomar(nome: Nome, principal: AgentesControle, container: ContainerDep) -> dict[str, Any]:
    return _resultado(container.controle.retomar(nome, _quem(principal, container)))


@controle_router.post("/agentes/{nome}/encerrar")
def encerrar(nome: Nome, body: EncerrarRequest, principal: AgentesControle, container: ContainerDep) -> dict[str, Any]:
    """Sem PIN, mas com confirmação explícita (a tela pergunta antes)."""
    if not body.confirmar:
        raise ValidationFailedError("Confirme para encerrar o agente.")
    return _resultado(container.controle.encerrar(nome, _quem(principal, container)))


def _quem(principal: Principal, container: ContainerDep) -> str:
    return container.auth.describe(principal)[0]


def _confirmar(principal: Principal, segredo: str, request: Request, container: ContainerDep) -> str:
    if principal.session_id is None:  # pragma: no cover - o escopo já impede tokens
        raise AuthenticationFailedError("Disponível apenas para sessões do painel.")
    return container.auth.confirmar(principal.session_id, segredo, client_ip(request))


def _resultado(r: Resultado) -> dict[str, Any]:
    return {"agentes": list(r.agentes), "imediato": r.imediato}


def _estado(e: EstadoControle) -> dict[str, Any]:
    return {
        "pausa_geral": e.geral.pausa_geral,
        "panico": e.geral.panico,
        "desde": iso(e.geral.desde),
        "por": e.geral.por,
        "runtime": e.runtime,
        "agentes": {
            c.agente: {"comando": c.comando.value, "motivo": c.motivo, "por": c.por, "em": iso(c.em)} for c in e.agentes
        },
    }
