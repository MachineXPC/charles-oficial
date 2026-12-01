"""Relatórios (somente leitura, agentes:read): o resumo dos agentes em JSON ou Markdown (NUC-32)."""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse

from ..domain.auth import Principal, Scope
from ..domain.relatorios import texto_markdown, texto_resumo
from .deps import ContainerDep, require
from .presenters import iso

AgentesRead = Annotated[Principal, Depends(require(Scope.AGENTES_READ))]
Dias = Annotated[int, Query(ge=1, le=31)]

relatorios_router = APIRouter(prefix="/api/v1", tags=["relatorios"])


@relatorios_router.get("/relatorios/agentes")
def resumo(_: AgentesRead, container: ContainerDep, dias: Dias = 1) -> dict[str, Any]:
    f = container.relatorios.fatos(dias)
    corpo = asdict(f)
    corpo["desde"], corpo["ate"] = iso(f.desde), iso(f.ate)
    corpo["texto"] = texto_resumo(f)  # o mesmo que iria para o Telegram
    return corpo


@relatorios_router.get("/relatorios/agentes.md", response_class=PlainTextResponse)
def resumo_markdown(_: AgentesRead, container: ContainerDep, dias: Dias = 1) -> PlainTextResponse:
    return PlainTextResponse(
        texto_markdown(container.relatorios.fatos(dias)),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="charles-resumo-agentes.md"'},
    )
