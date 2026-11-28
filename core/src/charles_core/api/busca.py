"""Busca universal (somente leitura, agentes:read). A auditoria só aparece para a sessão do painel."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from ..domain.auth import Principal, Scope
from ..domain.busca import CONSULTA_MAX, Fonte
from .deps import ContainerDep, require
from .presenters import iso

AgentesRead = Annotated[Principal, Depends(require(Scope.AGENTES_READ))]

busca_router = APIRouter(prefix="/api/v1", tags=["busca"])


@busca_router.get("/busca")
def buscar(
    principal: AgentesRead,
    container: ContainerDep,
    q: Annotated[str, Query(min_length=1, max_length=CONSULTA_MAX)],
    fonte: Annotated[list[Fonte] | None, Query()] = None,
    agente: Annotated[str | None, Query(max_length=40, pattern=r"^[a-z0-9][a-z0-9._-]{0,39}$")] = None,
    limite: Annotated[int, Query(ge=1, le=100)] = 30,
) -> dict[str, Any]:
    achados = container.busca.buscar(
        q,
        painel=principal.session_id is not None,
        fontes=frozenset(fonte) if fonte else None,
        agente=agente,
        limite=limite,
    )
    return {
        "resultados": [
            {
                "fonte": r.fonte.value,
                "ref": r.ref,
                "agente": r.agente,
                "em": iso(r.em),
                "titulo": r.titulo,
                "trechos": [{"texto": t.texto, "destaque": t.destaque} for t in r.trechos],
            }
            for r in achados
        ]
    }
