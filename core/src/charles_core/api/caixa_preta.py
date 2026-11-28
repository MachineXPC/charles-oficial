"""Caixa-preta: consultar, conferir a cadeia de hash e exportar (somente leitura, agentes:read).
Não há rota de escrita: só o próprio Core grava (pela atividade dos agentes e do Charles)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse

from ..domain.auth import Principal, Scope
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
