"""Caixa-preta: consultar, conferir a cadeia de hash e exportar (somente leitura, agentes:read).
Não há rota de escrita: só o próprio Core grava (pela atividade dos agentes e do Charles)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse

from ..domain.auth import Principal, Scope
from ..domain.log import filtro_log
from .deps import ContainerDep, require
from .presenters import iso

AgentesRead = Annotated[Principal, Depends(require(Scope.AGENTES_READ))]

caixa_preta_router = APIRouter(prefix="/api/v1", tags=["caixa-preta"])


@caixa_preta_router.get("/caixa-preta")
def listar(
    _: AgentesRead,
    container: ContainerDep,
    limite: Annotated[int, Query(ge=1, le=500)] = 100,
    agente: Annotated[str | None, Query(max_length=40, pattern=r"^[a-z0-9][a-z0-9._-]{0,39}$")] = None,
    antes_de: Annotated[int | None, Query(ge=1)] = None,
) -> dict[str, Any]:
    regs = container.caixa_preta.listar(limite, agente, antes_de)
    return {
        "registros": [
            {"id": r.id, "em": iso(r.em), "agente": r.agente, "tipo": r.tipo, "texto": r.texto, "hash": r.hash}
            for r in regs
        ]
    }


@caixa_preta_router.get("/log")
def log_ao_vivo(
    _: AgentesRead,
    container: ContainerDep,
    agente: Annotated[str | None, Query(max_length=40)] = None,
    tipo: Annotated[list[str] | None, Query()] = None,
    texto: Annotated[str | None, Query(max_length=100)] = None,
    antes_de: Annotated[int | None, Query(ge=1)] = None,
    depois_de: Annotated[int | None, Query(ge=0)] = None,
    limite: Annotated[int, Query(ge=1, le=500)] = 200,
) -> dict[str, Any]:
    """OFI-07: log ao vivo com filtros (agente, tipo, texto). A tela pede `depois_de=<último id>`
    a cada aviso do SSE "atividade" e junta as linhas novas no topo."""
    f = filtro_log(agente=agente, tipos=tipo, texto=texto, antes_de=antes_de, depois_de=depois_de, limite=limite)
    regs = container.caixa_preta.log(f)
    return {
        "linhas": [{"id": r.id, "em": iso(r.em), "agente": r.agente, "tipo": r.tipo, "texto": r.texto} for r in regs],
        "ultimo": regs[0].id if regs else depois_de,
    }


@caixa_preta_router.get("/caixa-preta/verificar")
def verificar(_: AgentesRead, container: ContainerDep) -> dict[str, Any]:
    v = container.caixa_preta.verificar()
    return {"ok": v.ok, "conferidos": v.conferidos, "quebra_em": v.quebra_em, "motivo": v.motivo}


@caixa_preta_router.get("/caixa-preta/exportar", response_class=PlainTextResponse)
def exportar(_: AgentesRead, container: ContainerDep) -> PlainTextResponse:
    return PlainTextResponse(
        container.caixa_preta.exportar(),
        media_type="application/x-ndjson",
        headers={"Content-Disposition": 'attachment; filename="charles-caixa-preta.jsonl"'},
    )
