"""Regras que o Daniel ensina (perguntar/negar, nunca aprovar) e precedentes de uma decisão.

Ler: agentes:read. Criar, ligar/desligar e apagar: agentes:decide (só o painel desbloqueado, sem
PIN, matriz 6.7: deixar mais restrito não precisa de PIN)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, status

from ..domain.auth import Principal, Scope
from ..domain.regras import Casamento, Efeito, Regra
from .deps import ContainerDep, require
from .presenters import iso
from .schemas import RegraAtivaRequest, RegraRequest

AgentesRead = Annotated[Principal, Depends(require(Scope.AGENTES_READ))]
AgentesDecide = Annotated[Principal, Depends(require(Scope.AGENTES_DECIDE))]
Id = Annotated[int, Path(ge=1)]

regras_router = APIRouter(prefix="/api/v1", tags=["regras"])


def regra_json(r: Regra) -> dict[str, Any]:
    return {
        "id": r.id,
        "efeito": r.efeito.value,
        "casamento": r.casamento.value,
        "padrao": r.padrao,
        "ferramenta": r.ferramenta,
        "agente": r.agente,
        "motivo": r.motivo,
        "ativa": r.ativa,
        "criada_por": r.criada_por,
        "criada_em": iso(r.criada_em),
    }


@regras_router.get("/regras")
def listar(_: AgentesRead, container: ContainerDep) -> dict[str, Any]:
    return {"regras": [regra_json(r) for r in container.regras.listar()]}


@regras_router.post("/regras", status_code=status.HTTP_201_CREATED)
def criar(body: RegraRequest, principal: AgentesDecide, container: ContainerDep) -> dict[str, Any]:
    quem = container.auth.describe(principal)[0]
    r = container.regras.criar(
        Efeito(body.efeito), Casamento(body.casamento), body.padrao, body.motivo, quem, body.ferramenta, body.agente
    )
    return regra_json(r)


@regras_router.put("/regras/{rid}/ativa")
def ativar(rid: Id, body: RegraAtivaRequest, principal: AgentesDecide, container: ContainerDep) -> dict[str, Any]:
    return regra_json(container.regras.ativar(rid, body.ativa, container.auth.describe(principal)[0]))


@regras_router.delete("/regras/{rid}", status_code=status.HTTP_204_NO_CONTENT)
def apagar(rid: Id, principal: AgentesDecide, container: ContainerDep) -> None:
    container.regras.apagar(rid, container.auth.describe(principal)[0])


@regras_router.get("/agentes/decisoes/{did}/precedentes")
def precedentes(did: Id, _: AgentesRead, container: ContainerDep) -> dict[str, Any]:
    """Só exibição: "da última vez você negou isto". Um precedente nunca decide nada."""
    achados = container.regras.precedentes(container.agentes.decisao(did))
    return {
        "precedentes": [
            {
                "decisao": p.decisao_id,
                "agente": p.agente,
                "status": p.status.value,
                "em": iso(p.resolvida_em),
                "resposta": p.resposta,
            }
            for p in achados
        ]
    }
