"""Auditoria (V3, NUC-05): consulta com filtro, só para a sessão do painel desbloqueada.

Logins, IPs e decisões não são para token nenhum (nem o do MCP, que é somente leitura): um token
vazado não pode virar mapa de quando e de onde o Daniel entra."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from ..domain.auditoria import LIMITE_MAX, LIMITE_PADRAO, TEXTO_MAX, filtro_auditoria
from ..domain.auth import Principal
from ..domain.errors import PermissionDeniedError, SessionLockedError
from ..domain.macros import NOME_MAX, PASSOS_MAX
from .deps import ContainerDep, PrincipalDep, client_ip
from .presenters import iso


def painel_desbloqueado(principal: PrincipalDep) -> Principal:
    if principal.session_id is None:
        raise PermissionDeniedError("A auditoria só aparece no painel, nunca para um token.")
    if principal.locked:
        raise SessionLockedError("Painel bloqueado. Desbloqueie com o PIN.")
    return principal


Painel = Annotated[Principal, Depends(painel_desbloqueado)]

auditoria_router = APIRouter(prefix="/api/v1", tags=["auditoria"])


@auditoria_router.get("/auditoria")
def consultar(
    _: Painel,
    container: ContainerDep,
    evento: Annotated[str | None, Query(max_length=40)] = None,
    texto: Annotated[str | None, Query(max_length=TEXTO_MAX)] = None,
    desde: datetime | None = None,
    ate: datetime | None = None,
    antes_de: Annotated[int | None, Query(ge=1)] = None,
    limite: Annotated[int, Query(ge=1, le=LIMITE_MAX)] = LIMITE_PADRAO,
) -> dict[str, Any]:
    filtro = filtro_auditoria(evento=evento, texto=texto, desde=desde, ate=ate, antes_de=antes_de, limite=limite)
    linhas = container.auditoria.consultar(filtro)
    return {
        "linhas": [{"id": e.id, "em": iso(e.at), "evento": e.event, "ip": e.ip, "detalhe": e.detail} for e in linhas],
        # Próxima página: passe este valor em antes_de. None = acabou.
        "antes_de": linhas[-1].id if len(linhas) == filtro.limite else None,
    }


@auditoria_router.get("/auditoria/eventos")
def eventos(_: Painel, container: ContainerDep) -> dict[str, list[str]]:
    return {"eventos": container.auditoria.eventos()}


class MacroRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nome: str = Field(min_length=1, max_length=NOME_MAX)
    passos: list[str] = Field(min_length=1, max_length=PASSOS_MAX)


@auditoria_router.post("/auditoria/macro")
def registrar_macro(body: MacroRequest, principal: Painel, request: Request, container: ContainerDep) -> dict[str, Any]:
    """OFI-14: o painel grava cada execução de macro ANTES de rodar o primeiro passo."""
    quem = container.auth.describe(principal)[0]
    m = container.auditoria.registrar_macro(quem, body.nome, body.passos, client_ip(request))
    return {"nome": m.nome, "passos": list(m.passos)}
