"""Uso dos agentes e o limite de simultâneos (NUC-14/15). Somente leitura (agentes:read).

Tokens e custo: "n/d" (null). Os hooks do Claude Code não informam isso; o Charles não estima."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from ..domain.auth import Principal, Scope
from ..domain.uso import sugerir_limite
from .deps import ContainerDep, require

AgentesRead = Annotated[Principal, Depends(require(Scope.AGENTES_READ))]

uso_router = APIRouter(prefix="/api/v1", tags=["uso"])


@uso_router.get("/agentes/uso")
def uso(
    _: AgentesRead,
    container: ContainerDep,
    dias: Annotated[int, Query(ge=1, le=31)] = 7,
) -> dict[str, Any]:
    ram = container.ram_total_mb
    return {
        "limite": container.agentes.limite,
        "ativos": container.agentes.ativos(),
        "ram_total_mb": ram,
        "limite_sugerido": sugerir_limite(ram),
        "dias": [
            {
                "agente": u.agente,
                "dia": u.dia.isoformat(),
                "acoes": u.acoes,
                "permissoes": u.permissoes,
                "minutos_ativo": round(u.ativo.total_seconds() / 60, 1),
                "tokens": None,
            }
            for u in container.caixa_preta.uso(dias)
        ],
    }
