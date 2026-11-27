"""Rotas dos agentes (IAs) e o fluxo ao vivo (SSE) que mantém todas as janelas em sincronia.

Etapa 1: o painel SÓ LÊ. A única escrita é o relato dos hooks, e só com token de escopo
`agentes:report` (sessões do painel nunca têm esse escopo)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from enum import StrEnum
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import StreamingResponse

from ..application.barramento import Assinatura
from ..domain.agentes import (
    DETALHE_MAX,
    OPCOES_MAX,
    PLANO_MAX,
    RESUMO_MAX,
    Evento,
    Passo,
    estado_do_passo,
    limpar_texto,
    validar_chave,
    validar_nome,
)
from ..domain.auth import Principal, Scope
from ..domain.errors import AuthenticationFailedError, ServiceUnavailableError
from . import presenters
from .deps import ContainerDep, client_ip, cookie_name, require
from .schemas import EventoAgenteRequest

StatusRead = Annotated[Principal, Depends(require(Scope.STATUS_READ))]
AgentesRead = Annotated[Principal, Depends(require(Scope.AGENTES_READ))]
AgentesReport = Annotated[Principal, Depends(require(Scope.AGENTES_REPORT))]

agentes_router = APIRouter(prefix="/api/v1", tags=["agentes"])

PING_SEGUNDOS = 15.0


@agentes_router.get("/agentes")
def listar(_: AgentesRead, container: ContainerDep) -> dict[str, Any]:
    return presenters.painel_agentes(container.agentes.painel())


@agentes_router.get("/agentes/resumo")
def resumo(_: StatusRead, container: ContainerDep) -> dict[str, Any]:
    """Só contagens: aparece até no modo vitrine (a faixa "N esperando você")."""
    return presenters.resumo_agentes(container.agentes.resumo())


@agentes_router.get("/agentes/decisoes")
def decisoes(
    _: AgentesRead,
    container: ContainerDep,
    resolvidas: Annotated[int, Query(ge=0, le=100)] = 0,
) -> dict[str, Any]:
    return {
        "pendentes": [presenters.decisao(d) for d in container.agentes.pendentes()],
        "resolvidas": [presenters.decisao(d) for d in container.agentes.resolvidas(resolvidas)] if resolvidas else [],
    }


@agentes_router.get("/agentes/atividade")
def atividade(
    _: AgentesRead,
    container: ContainerDep,
    limite: Annotated[int, Query(ge=1, le=300)] = 60,
    agente: Annotated[str | None, Query(max_length=40)] = None,
) -> dict[str, Any]:
    return {"itens": [presenters.atividade(a) for a in container.agentes.atividade(limite, agente)]}


@agentes_router.post("/agentes/eventos", status_code=status.HTTP_204_NO_CONTENT)
def receber_evento(body: EventoAgenteRequest, _: AgentesReport, container: ContainerDep) -> Response:
    container.agentes.registrar(_evento(body))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _evento(body: EventoAgenteRequest) -> Evento:
    plano = None
    if body.plano is not None:
        plano = tuple(
            Passo(limpar_texto(p.texto, 200, uma_linha=True) or "—", estado_do_passo(p.estado))
            for p in body.plano[:PLANO_MAX]
        )
    opcoes = tuple(o for o in (limpar_texto(x, 80, uma_linha=True) for x in body.opcoes[:OPCOES_MAX]) if o)
    return Evento(
        agente=validar_nome(body.agente),
        sessao=body.sessao,
        tipo=body.tipo,
        ferramenta=body.ferramenta,
        resumo=limpar_texto(body.resumo, RESUMO_MAX, uma_linha=True),
        detalhe=limpar_texto(body.detalhe, DETALHE_MAX),
        worktree=limpar_texto(body.worktree, 300, uma_linha=True),
        branch=limpar_texto(body.branch, 200, uma_linha=True),
        modo_permissao=body.modo_permissao,
        chave=validar_chave(body.chave),
        plano=plano,
        opcoes=opcoes,
    )


# ------------------------------------------------------------------ ao vivo (SSE)
class Situacao(StrEnum):
    OK = "ok"
    BLOQUEADA = "bloqueada"
    FIM = "fim"  # sessão expirou, saiu ou token revogado


async def fluxo(
    assinatura: Assinatura,
    situacao: Callable[[], Awaitable[Situacao]],
    desconectado: Callable[[], Awaitable[bool]],
    ping: float = PING_SEGUNDOS,
) -> AsyncIterator[str]:
    """Eventos SSE. Cada evento só diz O QUE mudou; a janela relê pela API (com as permissões dela).
    A cada volta, confere de novo a sessão: bloquear a tela ou sair também chega às outras janelas."""
    yield "retry: 5000\n\n"
    atual = await situacao()
    yield f"event: pronto\ndata: {atual.value}\n\n"
    while atual is not Situacao.FIM:
        topicos = await assinatura.proximos(ping)
        if await desconectado():
            return
        nova = await situacao()
        if nova is not atual:
            atual = nova
            yield f"event: sessao\ndata: {atual.value}\n\n"
            continue
        if not topicos:
            yield ": ping\n\n"  # mantém a conexão viva (proxies derrubam conexões paradas)
        for topico in sorted(topicos):
            yield f"event: {topico}\ndata: {{}}\n\n"


@agentes_router.get("/eventos")
async def eventos(request: Request, principal: StatusRead, container: ContainerDep) -> StreamingResponse:
    barramento = container.barramento
    if barramento.assinantes >= barramento.max_assinantes:
        raise ServiceUnavailableError("Janelas demais abertas ao mesmo tempo. Feche alguma e tente de novo.")
    cookie = request.cookies.get(cookie_name(container))
    bearer = request.headers.get("authorization", "").partition(" ")[2].strip()
    ip = client_ip(request)

    def conferir() -> Situacao:
        try:
            if principal.kind == "token":
                container.auth.authenticate_token(bearer, ip)
                return Situacao.OK
            p = container.auth.authenticate_session(cookie or "")
        except AuthenticationFailedError:
            return Situacao.FIM
        return Situacao.BLOQUEADA if p.locked else Situacao.OK

    async def situacao() -> Situacao:
        return await asyncio.to_thread(conferir)

    async def gerar() -> AsyncIterator[str]:
        try:
            async with barramento.assinar() as assinatura:
                async for parte in fluxo(assinatura, situacao, request.is_disconnected):
                    yield parte
        except ServiceUnavailableError:
            yield "event: lotado\ndata: {}\n\n"

    return StreamingResponse(
        gerar(),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no"},  # nenhum proxy deve segurar os eventos
    )
