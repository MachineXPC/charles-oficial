"""Regras que o Daniel ensina (perguntar/negar, nunca aprovar) e precedentes de uma decisão.

Ler: agentes:read. Criar, ligar/desligar e apagar: agentes:decide (só o painel desbloqueado, sem
PIN, matriz 6.7: deixar mais restrito não precisa de PIN)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, status

from ..domain.agentes import Decisao
from ..domain.auth import Principal, Scope
from ..domain.cartao import montar_cartao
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
    return {"precedentes": _precedentes(container, container.agentes.decisao(did))}


@regras_router.get("/agentes/decisoes/{did}/cartao")
def cartao(did: Id, _: AgentesRead, container: ContainerDep) -> dict[str, Any]:
    """Cartão de pedido da Cabine (CAB-04): intenção, comando, arquivos, risco, "se negar…" e
    precedentes. Textos fixos por ferramenta e nível de risco; nada gerado por modelo."""
    d = container.agentes.decisao(did)
    agente = container.agentes.agente(d.agente)
    c = montar_cartao(d, agente.plano if agente else ())
    return {
        "decisao": c.decisao_id,
        "agente": c.agente,
        "tipo": c.tipo.value,
        "ferramenta": c.ferramenta,
        "resumo": d.resumo,
        "intencao": c.intencao,
        "comando": c.comando,
        "arquivos": list(c.arquivos),
        "arquivos_estimados": c.arquivos_estimados,
        "risco": c.risco.value,
        "por_que_risco": c.por_que_risco,
        "se_negar": c.se_negar,
        "opcoes": list(d.opcoes),
        "status": d.status.value,
        "precedentes": _precedentes(container, d),
    }


def _precedentes(container: ContainerDep, d: Decisao) -> list[dict[str, Any]]:
    return [
        {
            "decisao": p.decisao_id,
            "agente": p.agente,
            "status": p.status.value,
            "em": iso(p.resolvida_em),
            "resposta": p.resposta,
        }
        for p in container.regras.precedentes(d)
    ]
