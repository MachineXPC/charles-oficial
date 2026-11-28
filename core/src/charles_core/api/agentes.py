"""Rotas dos agentes (IAs) e o fluxo ao vivo (SSE) que mantém todas as janelas em sincronia.

Etapa 1: o painel SÓ LÊ. A única escrita é o relato dos hooks, e só com token de escopo
`agentes:report` (sessões do painel nunca têm esse escopo)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from enum import StrEnum
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from fastapi.responses import StreamingResponse

from ..application.barramento import Assinatura
from ..domain.agentes import (
    DETALHE_MAX,
    OPCOES_MAX,
    PLANO_MAX,
    RESUMO_MAX,
    Evento,
    Modo,
    Passo,
    estado_do_passo,
    limpar_texto,
    validar_chave,
    validar_nome,
)
from ..domain.auth import Principal, Scope
from ..domain.errors import AuthenticationFailedError, ServiceUnavailableError, ValidationFailedError
from . import presenters
from .deps import ContainerDep, client_ip, cookie_name, require
from .schemas import DecidirRequest, EventoAgenteRequest, MensagemRequest, ModoRequest, RetirarRequest

StatusRead = Annotated[Principal, Depends(require(Scope.STATUS_READ))]
AgentesRead = Annotated[Principal, Depends(require(Scope.AGENTES_READ))]
AgentesReport = Annotated[Principal, Depends(require(Scope.AGENTES_REPORT))]
AgentesDecide = Annotated[Principal, Depends(require(Scope.AGENTES_DECIDE))]

agentes_router = APIRouter(prefix="/api/v1", tags=["agentes"])

PING_SEGUNDOS = 15.0


@agentes_router.get("/agentes")
def listar(_: AgentesRead, container: ContainerDep) -> dict[str, Any]:
    return presenters.painel_agentes(container.agentes.painel())


@agentes_router.get("/agentes/resumo")
def resumo(_: StatusRead, container: ContainerDep) -> dict[str, Any]:
    """Só contagens e o modo: aparece até no modo vitrine (a faixa "N esperando você" e o selo do
    sistema atual ficam em toda janela, regra R1). O modo não é segredo; o que os agentes fazem é."""
    return {**presenters.resumo_agentes(container.agentes.resumo()), "modo": container.agentes.modo.value}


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


@agentes_router.post("/agentes/eventos", response_model=None)
def receber_evento(body: EventoAgenteRequest, _: AgentesReport, container: ContainerDep) -> Response | dict[str, Any]:
    acao, motivo = container.agentes.registrar_com_motivo(_evento(body))
    if acao is None:
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    # Pedido de permissão/pergunta: o hook fica sabendo se espera você, se o modo aprovou leitura
    # ou se uma regra sua negou (com o motivo, que o agente lê). "motivo" é campo novo (R6).
    corpo: dict[str, Any] = {"acao": acao.value, "modo": container.agentes.modo.value}
    if motivo:
        corpo["motivo"] = motivo
    return corpo


@agentes_router.get("/agentes/decisoes/resposta")
def resposta_da_decisao(
    _: AgentesReport,
    container: ContainerDep,
    agente: Annotated[str, Query(min_length=1, max_length=40)],
    chave: Annotated[str, Query(pattern=r"^[0-9a-f]{16,64}$")],
) -> dict[str, Any]:
    """O hook do agente pergunta aqui, enquanto espera, se você já decidiu na bancada."""
    d = container.agentes.resposta_para(agente, chave)
    if d is None:
        return {"status": "desconhecida"}
    return {"status": d.status.value, "resolvida_por": d.resolvida_por, "resposta": d.resposta}


@agentes_router.post("/agentes/decisoes/{decisao_id}/decidir")
def decidir(
    decisao_id: Annotated[int, Path(ge=1, le=2**31)],
    body: DecidirRequest,
    principal: AgentesDecide,
    request: Request,
    container: ContainerDep,
) -> dict[str, Any]:
    """Aprovar, negar ou responder pela bancada. Exige o PIN a cada decisão; só sessão do painel,
    desbloqueada (o escopo agentes:decide não existe em token nem no modo vitrine)."""
    quem = _confirmar(principal, body.segredo, request, container)
    d = container.agentes.decidir(decisao_id, body.escolha, body.resposta, quem)
    return presenters.decisao(d)


@agentes_router.put("/agentes/modo")
def trocar_modo(
    body: ModoRequest, principal: AgentesDecide, request: Request, container: ContainerDep
) -> dict[str, Any]:
    """Matriz de PIN (V3): ir para o autônomo (menos controle) pede o PIN; voltar para co-piloto ou
    manual (mais controle) não pede — dar mais controle ao Daniel nunca deve ser difícil."""
    if body.modo is Modo.AUTONOMO or body.segredo is not None:
        if body.segredo is None:
            raise ValidationFailedError("Trocar para o modo autônomo (Missão) exige o PIN.")
        quem = _confirmar(principal, body.segredo, request, container)
    else:
        quem = container.auth.describe(principal)[0]
    container.agentes.trocar_modo(body.modo, quem)
    return {"modo": container.agentes.modo.value}


@agentes_router.get("/agentes/mensagens")
def listar_mensagens(
    _: AgentesRead, container: ContainerDep, limite: Annotated[int, Query(ge=1, le=200)] = 50
) -> dict[str, Any]:
    return {"mensagens": [presenters.mensagem(m) for m in container.agentes.mensagens(limite)]}


@agentes_router.post("/agentes/mensagens", status_code=status.HTTP_201_CREATED)
def enviar_mensagem(body: MensagemRequest, principal: AgentesDecide, container: ContainerDep) -> dict[str, Any]:
    quem = container.auth.describe(principal)[0]
    return presenters.mensagem(container.agentes.enviar_mensagem(body.agente, body.texto, quem))


@agentes_router.post("/agentes/mensagens/retirar")
def retirar_mensagens(body: RetirarRequest, _: AgentesReport, container: ContainerDep) -> dict[str, Any]:
    """O hook entrega ao agente, quando ele termina a vez, as mensagens que você mandou."""
    return {"mensagens": [presenters.mensagem(m) for m in container.agentes.retirar_mensagens(body.agente)]}


def _confirmar(principal: Principal, segredo: str, request: Request, container: ContainerDep) -> str:
    if principal.session_id is None:  # pragma: no cover - o escopo já impede tokens
        raise AuthenticationFailedError("Disponível apenas para sessões do painel.")
    return container.auth.confirmar(principal.session_id, segredo, client_ip(request))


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
