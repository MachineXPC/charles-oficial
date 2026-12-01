"""Busca universal (somente leitura, agentes:read). A auditoria só aparece para a sessão do painel.
Arquivos (`/busca/arquivos`): só a sessão do painel desbloqueada — conteúdo de arquivo não é para token."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from ..domain.auth import Principal, Scope
from ..domain.busca import ACHADOS_ARQUIVO_MAX, CONSULTA_MAX, Fonte, Trecho
from .auditoria import Painel
from .deps import ContainerDep, require
from .presenters import iso

AgentesRead = Annotated[Principal, Depends(require(Scope.AGENTES_READ))]

busca_router = APIRouter(prefix="/api/v1", tags=["busca"])


def _trechos(trechos: tuple[Trecho, ...]) -> list[dict[str, Any]]:
    return [{"texto": t.texto, "destaque": t.destaque} for t in trechos]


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
                "trechos": _trechos(r.trechos),
            }
            for r in achados
        ]
    }


@busca_router.get("/busca/arquivos")
def buscar_arquivos(
    _: Painel,
    container: ContainerDep,
    q: Annotated[str, Query(min_length=1, max_length=CONSULTA_MAX)],
    limite: Annotated[int, Query(ge=1, le=ACHADOS_ARQUIVO_MAX)] = 50,
) -> dict[str, Any]:
    achados = container.busca.buscar_arquivos(q, limite=limite)
    return {
        "raizes": container.busca.raizes_arquivos(),
        "resultados": [
            {"raiz": a.raiz, "caminho": a.caminho, "linha": a.linha, "trechos": _trechos(a.trechos)} for a in achados
        ],
    }
