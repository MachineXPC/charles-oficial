"""API do Nemotron: chat com o assistente de inteligência do Charles V3."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from ..application.nemotron import NemotronExecutor, NemotronService
from ..application.nemotron_manager import NemotronManager
from ..application.orquestrador import MultiAgentOrchestrator
from ..application.ports import AuditLog
from ..domain.auth import Principal, Scope
from ..domain.ferramentas import SolicitacaoAprovacao, aprovar, criar_aprovacao, usar_aprovacao
from ..domain.missoes import Coleira
from ..domain.nemotron import ChamadaFerramenta, TipoFerramentaNemotron
from ..domain.uso import Orcamento
from .deps import ContainerDep, client_ip, require
from .schemas import FerramentaAprovarRequest

AgentesRead = Annotated[Principal, Depends(require(Scope.AGENTES_READ))]
AgentesControle = Annotated[Principal, Depends(require(Scope.AGENTES_CONTROLE))]

nemotron_router = APIRouter(prefix="/api/v1/nemotron", tags=["nemotron"])


class _Corpo(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChatRequest(_Corpo):
    mensagem: str = Field(min_length=1, max_length=8000)
    agente: str | None = Field(default=None, max_length=40)
    missao: int | None = Field(default=None, ge=1)
    historico: list[str] = Field(default_factory=list, max_length=20)
    ferramentas: list[str] | None = None
    executar_ferramentas: bool = False


class ChatResponse(BaseModel):
    texto: str
    chamadas_ferramenta: list[dict[str, Any]] = []
    plano_proposto: dict[str, Any] | None = None
    requer_aprovacao_humana: bool = False
    metadados: dict[str, Any] | None = None


class FerramentaExecRequest(_Corpo):
    """Requisição para executar uma ferramenta aprovada pelo usuário."""

    ferramenta: str
    argumentos: dict[str, Any] = Field(default_factory=dict)
    agente: str | None = Field(default=None, max_length=40)
    missao: int | None = Field(default=None, ge=1)


def get_nemotron_service(container: ContainerDep) -> NemotronService:
    """Obtém o serviço Nemotron do container (já construído no bootstrap)."""
    if container.nemotron_service is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="NemotronService não configurado")
    return container.nemotron_service


def get_nemotron_manager(container: ContainerDep) -> NemotronManager:
    """Obtém o gerente Nemotron do container."""
    if container.nemotron_manager is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="NemotronManager não configurado",
        )
    return container.nemotron_manager


def get_orquestrador(container: ContainerDep) -> MultiAgentOrchestrator:
    """Obtém o orquestrador multiagente do container."""
    if container.orquestrador is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Orquestrador multiagente não configurado",
        )
    return container.orquestrador


@nemotron_router.get("/status")
def nemotron_status(_: AgentesRead, container: ContainerDep) -> dict[str, Any]:
    """Verifica se o Nemotron está disponível."""
    return {
        "disponivel": container.nemotron is not None and container.nemotron.disponivel,
        "modelo": container.settings.agentes.modelo_nemotron or "nvidia/nemotron-3-ultra-550b-a55b",
        "demo": container.demo,
    }


@nemotron_router.post("/chat", response_model=ChatResponse)
def nemotron_chat(
    body: ChatRequest,
    principal: AgentesControle,
    container: ContainerDep,
    service: Annotated[NemotronService, Depends(get_nemotron_service)],
) -> ChatResponse:
    """Conversa com o Nemotron (sem execução automática de ferramentas)."""
    if not service.disponivel:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Nemotron não disponível")

    ferramentas = None
    if body.ferramentas:
        try:
            ferramentas = tuple(TipoFerramentaNemotron(f) for f in body.ferramentas)
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Ferramenta inválida: {e}"
            ) from e

    quem = container.auth.describe(principal)[0]

    try:
        resposta = service.processar(
            mensagem=body.mensagem,
            principal=quem,
            agente=body.agente,
            missao=body.missao,
            historico=body.historico,
            ferramentas=ferramentas,
        )
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Erro no Nemotron: {e}") from e

    return ChatResponse(
        texto=resposta.texto,
        chamadas_ferramenta=[
            {
                "ferramenta": c.ferramenta.value,
                "argumentos": c.argumentos,
                "requer_aprovacao": c.requer_aprovacao,
                "descricao": c.descricao,
            }
            for c in resposta.chamadas_ferramenta
        ],
        plano_proposto=(
            {
                "passos": list(resposta.plano_proposto.passos),
                "estimativa_acoes": resposta.plano_proposto.estimativa_acoes,
                "estimativa_minutos": resposta.plano_proposto.estimativa_minutos,
                "riscos_identificados": list(resposta.plano_proposto.riscos_identificados),
                "requer_aprovacao": resposta.plano_proposto.requer_aprovacao,
            }
            if resposta.plano_proposto
            else None
        ),
        requer_aprovacao_humana=resposta.requer_aprovacao_humana,
        metadados=resposta.metadados,
    )


@nemotron_router.post("/chat/executar", response_model=ChatResponse)
async def nemotron_chat_executar(
    body: ChatRequest,
    principal: AgentesControle,
    container: ContainerDep,
    service: Annotated[NemotronService, Depends(get_nemotron_service)],
) -> ChatResponse:
    """Conversa com o Nemotron COM execução automática de ferramentas (até aprovação).

    Usa max_iteracoes do config (nemotron_max_iteracoes). Para continuação explícita,
    use /chat/continuar com o estado_continuacao retornado nos metadados.
    """
    if not service.disponivel:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Nemotron não disponível")

    ferramentas = None
    if body.ferramentas:
        try:
            ferramentas = tuple(TipoFerramentaNemotron(f) for f in body.ferramentas)
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Ferramenta inválida: {e}"
            ) from e

    quem = container.auth.describe(principal)[0]

    try:
        resposta = await service.processar_com_ferramentas(
            mensagem=body.mensagem,
            principal=quem,
            agente=body.agente,
            missao=body.missao,
            historico=body.historico,
            ferramentas=ferramentas,
            # max_iteracoes=None usa o valor do config do serviço
        )
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Erro no Nemotron: {e}") from e

    return ChatResponse(
        texto=resposta.texto,
        chamadas_ferramenta=[
            {
                "ferramenta": c.ferramenta.value,
                "argumentos": c.argumentos,
                "requer_aprovacao": c.requer_aprovacao,
                "descricao": c.descricao,
            }
            for c in resposta.chamadas_ferramenta
        ],
        plano_proposto=(
            {
                "passos": list(resposta.plano_proposto.passos),
                "estimativa_acoes": resposta.plano_proposto.estimativa_acoes,
                "estimativa_minutos": resposta.plano_proposto.estimativa_minutos,
                "riscos_identificados": list(resposta.plano_proposto.riscos_identificados),
                "requer_aprovacao": resposta.plano_proposto.requer_aprovacao,
            }
            if resposta.plano_proposto
            else None
        ),
        requer_aprovacao_humana=resposta.requer_aprovacao_humana,
        metadados=resposta.metadados,
    )


class ChatContinuarRequest(_Corpo):
    """Continua execução após limite de iterações ou aprovação."""

    estado_continuacao: dict[str, Any] = Field(..., description="Estado salvo do metadados.estado_continuacao")
    mensagem: str = Field(default="CONTINUAR", max_length=8000)
    agente: str | None = Field(default=None, max_length=40)
    missao: int | None = Field(default=None, ge=1)
    ferramentas: list[str] | None = None


@nemotron_router.post("/chat/continuar", response_model=ChatResponse)
async def nemotron_chat_continuar(
    body: ChatContinuarRequest,
    principal: AgentesControle,
    container: ContainerDep,
    service: Annotated[NemotronService, Depends(get_nemotron_service)],
) -> ChatResponse:
    """Continua execução do Nemotron após atingir limite de iterações ou aguardar aprovação."""
    if not service.disponivel:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Nemotron não disponível")

    ferramentas = None
    if body.ferramentas:
        try:
            ferramentas = tuple(TipoFerramentaNemotron(f) for f in body.ferramentas)
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Ferramenta inválida: {e}"
            ) from e

    quem = container.auth.describe(principal)[0]

    try:
        resposta = await service.processar_com_ferramentas(
            mensagem=body.mensagem,
            principal=quem,
            agente=body.agente,
            missao=body.missao,
            historico=[],  # histórico já está no estado_continuacao
            ferramentas=ferramentas,
            estado_anterior=body.estado_continuacao,
        )
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Erro no Nemotron: {e}") from e

    return ChatResponse(
        texto=resposta.texto,
        chamadas_ferramenta=[
            {
                "ferramenta": c.ferramenta.value,
                "argumentos": c.argumentos,
                "requer_aprovacao": c.requer_aprovacao,
                "descricao": c.descricao,
            }
            for c in resposta.chamadas_ferramenta
        ],
        plano_proposto=(
            {
                "passos": list(resposta.plano_proposto.passos),
                "estimativa_acoes": resposta.plano_proposto.estimativa_acoes,
                "estimativa_minutos": resposta.plano_proposto.estimativa_minutos,
                "riscos_identificados": list(resposta.plano_proposto.riscos_identificados),
                "requer_aprovacao": resposta.plano_proposto.requer_aprovacao,
            }
            if resposta.plano_proposto
            else None
        ),
        requer_aprovacao_humana=resposta.requer_aprovacao_humana,
        metadados=resposta.metadados,
    )


@nemotron_router.post("/chat/stream")
async def nemotron_chat_stream(
    body: ChatRequest,
    principal: AgentesControle,
    container: ContainerDep,
    service: Annotated[NemotronService, Depends(get_nemotron_service)],
) -> StreamingResponse:
    """Conversa com streaming real (Server-Sent Events) e execução de ferramentas."""

    if not service.disponivel:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Nemotron não disponível")

    ferramentas = None
    if body.ferramentas:
        try:
            ferramentas = tuple(TipoFerramentaNemotron(f) for f in body.ferramentas)
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Ferramenta inválida: {e}"
            ) from e

    quem = container.auth.describe(principal)[0]

    async def generate() -> AsyncIterator[str]:
        try:
            async for chunk in service.processar_stream_com_ferramentas(
                mensagem=body.mensagem,
                principal=quem,
                agente=body.agente,
                missao=body.missao,
                historico=body.historico,
                ferramentas=ferramentas,
            ):
                payload = {
                    "texto": chunk.texto,
                    "chamadas_ferramenta": [
                        {
                            "ferramenta": c.ferramenta.value,
                            "argumentos": c.argumentos,
                            "requer_aprovacao": c.requer_aprovacao,
                            "descricao": c.descricao,
                        }
                        for c in chunk.chamadas_ferramenta
                    ],
                    "plano_proposto": (
                        {
                            "passos": list(chunk.plano_proposto.passos),
                            "estimativa_acoes": chunk.plano_proposto.estimativa_acoes,
                            "estimativa_minutos": chunk.plano_proposto.estimativa_minutos,
                            "riscos_identificados": list(chunk.plano_proposto.riscos_identificados),
                            "requer_aprovacao": chunk.plano_proposto.requer_aprovacao,
                        }
                        if chunk.plano_proposto
                        else None
                    ),
                    "requer_aprovacao_humana": chunk.requer_aprovacao_humana,
                    "metadados": chunk.metadados,
                }
                yield f"data: {json.dumps(payload)}\\n\\n"
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)})}\\n\\n"

    return StreamingResponse(generate(), media_type="text/event-stream")


@nemotron_router.post("/ferramenta/aprovar")
async def aprovar_ferramenta(
    body: FerramentaAprovarRequest,
    principal: AgentesControle,
    container: ContainerDep,
    service: Annotated[NemotronService, Depends(get_nemotron_service)],
) -> dict[str, Any]:
    """Aprova a execução de uma ferramenta pelo Nemotron (exige PIN)."""
    if not service.disponivel:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Nemotron não disponível")

    if container.aprovacao_ferramenta is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Aprovação de ferramenta não configurada",
        )

    # Verifica PIN
    quem = _confirmar_painel(principal, body.segredo, container)

    # Busca a aprovação pendente - precisamos buscar pela ferramenta/argumentos
    # Como não temos o ID direto, vamos buscar pela combinação ferramenta+argumentos
    # Em uma implementação completa, o frontend passaria o ID da aprovação
    # Por simplicidade, criamos uma nova aprovação se não existir

    solicitacao = SolicitacaoAprovacao(
        ferramenta=body.ferramenta,
        argumentos=body.argumentos,
        agente=body.agente,
        missao=body.missao,
        solicitante=container.auth.describe(principal)[0],
        ttl_segundos=300,
    )

    # Para simplicidade, criamos e aprovamos direto (em produção, buscaríamos a pendente)
    aprovacao = criar_aprovacao(solicitacao, datetime.now())
    aprovacao_aprovada = aprovar(aprovacao, quem, datetime.now())

    # Salva no store
    if container.aprovacao_ferramenta is not None:
        container.aprovacao_ferramenta.criar(aprovacao_aprovada)

    # Auditoria
    auditoria_log = container.auditoria._log
    if auditoria_log:
        auditoria_log.record(
            "ferramenta_aprovada",
            datetime.now(),
            None,
            f"{quem} aprovou execução de ferramenta '{body.ferramenta}'",
        )

    return {
        "sucesso": True,
        "aprovacao_id": aprovacao_aprovada.id,
        "ferramenta": body.ferramenta,
        "expira_em": aprovacao_aprovada.expiracao.isoformat() if aprovacao_aprovada.expiracao else None,
    }


@nemotron_router.post("/ferramenta/executar")
async def executar_ferramenta_aprovada(
    body: FerramentaExecRequest,
    principal: AgentesControle,
    container: ContainerDep,
    service: Annotated[NemotronService, Depends(get_nemotron_service)],
) -> dict[str, Any]:
    """Executa uma ferramenta que foi aprovada pelo usuário (via PIN)."""
    if not service.disponivel:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Nemotron não disponível")

    if container.aprovacao_ferramenta is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Aprovação de ferramenta não configurada",
        )

    try:
        ferramenta = TipoFerramentaNemotron(body.ferramenta)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Ferramenta inválida: {body.ferramenta}"
        ) from e

    # Busca a aprovação
    aprovacao = container.aprovacao_ferramenta.obter(body.aprovacao_id)  # type: ignore[attr-defined]
    if aprovacao is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Aprovação não encontrada")

    # Verifica se a aprovação é válida
    if aprovacao.expirada:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Aprovação expirada")
    if aprovacao.aprovadora is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Aprovação não concedida")
    if aprovacao.usada:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Aprovação já foi usada")

    # Verifica se a ferramenta/argumentos conferem
    if aprovacao.ferramenta != body.ferramenta or aprovacao.argumentos != body.argumentos:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ferramenta/argumentos não conferem com a aprovação",
        )

    # Marca como usada
    usar_aprovacao(aprovacao, datetime.now())
    container.aprovacao_ferramenta.usar(body.aprovacao_id, datetime.now())  # type: ignore[attr-defined]

    # Cria executor para esta execução específica
    auditoria_log = container.auditoria._log
    if auditoria_log is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Audit log not configured")
    # auditoria_log is guaranteed to be not None here due to the check above
    auditoria_log_typed: AuditLog = auditoria_log
    executor = NemotronExecutor(
        agente_selecionado=body.agente,
        missao_selecionada=body.missao,
        oficina=container.oficina,
        missoes=container.missoes,
        agentes=container.agentes,
        controle=container.controle,
        busca=container.busca,
        caixa_preta=container.caixa_preta,
        auditoria=auditoria_log_typed,
        clock=container.auth._clock,
        barramento=container.barramento,
        principal=container.auth.describe(principal)[0],
        aprovacao_store=container.aprovacao_ferramenta,
    )

    chamada = ChamadaFerramenta(
        ferramenta=ferramenta,
        argumentos=body.argumentos,
        requer_aprovacao=False,  # Já foi aprovada
        descricao=f"Execução aprovada pelo usuário: {body.ferramenta}",
    )

    resultado = await executor.executar(chamada)

    if resultado.sucesso:
        return {"sucesso": True, "dados": resultado.dados}
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=resultado.erro or "Erro ao executar ferramenta")


def _confirmar_painel(principal: Principal, segredo: str, container: ContainerDep) -> str:
    """Confirma a identidade do usuário do painel via PIN/senha."""
    if principal.session_id is None:
        raise HTTPException(status_code=401, detail="Disponível apenas para sessões do painel.")
    return container.auth.confirmar(
        principal.session_id, segredo, client_ip(Request(scope={"type": "http", "client": ("127.0.0.1", 8000)}))
    )


# =====================================================================
# NemotronManager: orquestração multi-agente (Planner/Executor/Reviewer)
# =====================================================================


class ManagerObjetivoRequest(_Corpo):
    objetivo: str = Field(min_length=1, max_length=5000)
    prioridade: str = Field(default="media", pattern="^(baixa|media|alta|critica)$")
    prazo: datetime | None = None
    orcamento_acoes: int | None = Field(default=None, ge=1, le=500)
    orcamento_minutos: int | None = Field(default=None, ge=1, le=1440)
    coleira_pastas: list[str] = Field(default_factory=list, max_length=10)
    coleira_ferramentas: list[str] = Field(default_factory=list, max_length=10)
    coleira_horario: str | None = None
    repositorio: str | None = Field(default=None, max_length=200)


class ManagerPlanoResponse(BaseModel):
    missao_id: int
    objetivo: str
    tarefas: list[dict[str, Any]]
    criado_em: str


class ManagerStatusResponse(BaseModel):
    missao_id: int
    missao_titulo: str
    missao_estado: str
    tarefas: list[dict[str, Any]]
    progresso: dict[str, int]


def _parse_horario(horario_str: str | None) -> tuple[int, int] | None:
    """Converte string 'HH:MM-HH:MM' em tupla (inicio_minutos, fim_minutos)."""
    if not horario_str:
        return None
    try:
        inicio_str, fim_str = horario_str.split("-")
        hi, mi = map(int, inicio_str.split(":"))
        hf, mf = map(int, fim_str.split(":"))
        return (hi * 60 + mi, hf * 60 + mf)
    except Exception:
        return None


@nemotron_router.post("/manager/objetivo", response_model=ManagerPlanoResponse)
def manager_criar_objetivo(
    body: ManagerObjetivoRequest,
    principal: AgentesControle,
    container: ContainerDep,
    manager: Annotated[NemotronManager, Depends(get_nemotron_manager)],
) -> ManagerPlanoResponse:
    """Recebe objetivo do usuário, cria missão, planeja e delega a agentes especializados."""
    quem = container.auth.describe(principal)[0]

    try:
        orcamento = Orcamento(
            max_acoes=body.orcamento_acoes or 100,
            max_minutos=body.orcamento_minutos or 60,
        )
        coleira = Coleira(
            pastas=tuple(body.coleira_pastas),
            ferramentas=tuple(body.coleira_ferramentas),
            horario=_parse_horario(body.coleira_horario),
        )

        plano = manager.processar_objetivo(
            objetivo=body.objetivo,
            autor=quem,
            prioridade=body.prioridade,
            prazo=body.prazo,
            orcamento=orcamento,
            coleira=coleira,
            repositorio=body.repositorio,
        )

        return ManagerPlanoResponse(
            missao_id=plano.missao_id,
            objetivo=plano.objetivo,
            tarefas=[
                {
                    "id": t.id,
                    "papel": t.papel.value,
                    "objetivo": t.objetivo,
                    "dependencias": list(t.dependencias),
                    "limites": {
                        "max_acoes": t.limites.max_acoes,
                        "max_minutos": t.limites.max_minutos,
                        "escopo_arquivos": list(t.limites.escopo_arquivos),
                        "ferramentas_permitidas": [f.value for f in t.limites.ferramentas_permitidas],
                    },
                    "estado": t.estado.value,
                }
                for t in plano.tarefas
            ],
            criado_em=plano.criado_em.isoformat(),
        )

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro ao processar objetivo",
        ) from e


@nemotron_router.post("/manager/{missao_id}/executar", response_model=ManagerStatusResponse)
async def manager_executar_plano(
    missao_id: int,
    principal: AgentesControle,
    container: ContainerDep,
    manager: Annotated[NemotronManager, Depends(get_nemotron_manager)],
) -> ManagerStatusResponse:
    """Inicia execução das tarefas do plano (respeita dependências)."""
    quem = container.auth.describe(principal)[0]

    try:
        await manager.executar_plano(missao_id, quem)
        status_dict = manager.obter_status(missao_id)
        return ManagerStatusResponse(**status_dict)

    except KeyError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro ao executar plano",
        ) from e


@nemotron_router.get("/manager/{missao_id}/status", response_model=ManagerStatusResponse)
def manager_status(
    missao_id: int,
    _: AgentesRead,
    container: ContainerDep,
    manager: Annotated[NemotronManager, Depends(get_nemotron_manager)],
) -> ManagerStatusResponse:
    """Retorna status consolidado da missão e seus agentes."""
    try:
        status_dict = manager.obter_status(missao_id)
        return ManagerStatusResponse(**status_dict)
    except KeyError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro ao obter status",
        ) from e


# =====================================================================
# MultiAgentOrchestrator: orquestração completa Planner → Executor → Reviewer
# =====================================================================


class OrquestradorObjetivoRequest(_Corpo):
    objetivo: str = Field(min_length=1, max_length=5000)
    missao_id: int = Field(ge=1, description="ID da missão existente")
    orcamento_acoes: int | None = Field(default=None, ge=1, le=500)
    orcamento_minutos: int | None = Field(default=None, ge=1, le=1440)
    coleira_pastas: list[str] = Field(default_factory=list, max_length=10)
    coleira_ferramentas: list[str] = Field(default_factory=list, max_length=10)


class OrquestradorPlanoResponse(BaseModel):
    plano_id: int
    missao_id: int
    objetivo: str
    versao: int
    estado: str
    tarefas: list[dict[str, Any]]
    criado_em: str


class OrquestradorStatusResponse(BaseModel):
    plano_id: int
    missao_id: int
    objetivo: str
    versao: int
    estado: str
    tarefas: list[dict[str, Any]]
    progresso: dict[str, int]


class OrquestradorAprovarRequest(_Corpo):
    autor: str = Field(min_length=1, max_length=64)
    motivo: str | None = None


class OrquestradorRejeitarRequest(_Corpo):
    autor: str = Field(min_length=1, max_length=64)
    motivo: str = Field(min_length=1, max_length=500)


class OrquestradorCancelarRequest(_Corpo):
    autor: str = Field(min_length=1, max_length=64)
    motivo: str = Field(min_length=1, max_length=500)


@nemotron_router.post("/orquestrador/objetivo", response_model=OrquestradorPlanoResponse)
async def orquestrador_criar_objetivo(
    body: OrquestradorObjetivoRequest,
    principal: AgentesControle,
    container: ContainerDep,
    orquestrador: Annotated[MultiAgentOrchestrator, Depends(get_orquestrador)],
) -> OrquestradorPlanoResponse:
    """Recebe objetivo, cria plano multiagente e inicia orquestração."""
    quem = container.auth.describe(principal)[0]

    try:
        plano = await orquestrador.processar_objetivo(
            missao_id=body.missao_id,
            objetivo=body.objetivo,
            autor=quem,
            orcamento_acoes=body.orcamento_acoes or 100,
            orcamento_minutos=body.orcamento_minutos or 60,
            coleira_pastas=tuple(body.coleira_pastas),
            coleira_ferramentas=tuple(body.coleira_ferramentas),
        )

        return OrquestradorPlanoResponse(
            plano_id=plano.id,
            missao_id=plano.missao_id,
            objetivo=plano.objetivo,
            versao=plano.versao,
            estado=plano.estado.value,
            tarefas=[
                {
                    "id": t.id,
                    "tarefa_id": t.tarefa_id,
                    "papel": t.papel.value,
                    "objetivo": t.objetivo,
                    "dependencias": list(t.dependencias),
                    "estado": t.estado.value,
                }
                for t in orquestrador._repo.listar_tarefas_plano(plano.id)
            ],
            criado_em=plano.criado_em.isoformat(),
        )

    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro ao processar objetivo",
        ) from e


@nemotron_router.post("/orquestrador/{plano_id}/aprovar", response_model=OrquestradorPlanoResponse)
async def orquestrador_aprovar_plano(
    plano_id: int,
    body: OrquestradorAprovarRequest,
    principal: AgentesControle,
    container: ContainerDep,
    orquestrador: Annotated[MultiAgentOrchestrator, Depends(get_orquestrador)],
) -> OrquestradorPlanoResponse:
    """Aprova um plano que estava aguardando aprovação humana."""
    try:
        plano = await orquestrador.aprovar_plano(plano_id, body.autor or container.auth.describe(principal)[0])

        return OrquestradorPlanoResponse(
            plano_id=plano.id,
            missao_id=plano.missao_id,
            objetivo=plano.objetivo,
            versao=plano.versao,
            estado=plano.estado.value,
            tarefas=[
                {
                    "id": t.id,
                    "tarefa_id": t.tarefa_id,
                    "papel": t.papel.value,
                    "objetivo": t.objetivo,
                    "dependencias": list(t.dependencias),
                    "estado": t.estado.value,
                }
                for t in orquestrador._repo.listar_tarefas_plano(plano.id)
            ],
            criado_em=plano.criado_em.isoformat(),
        )

    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro ao aprovar plano",
        ) from e


@nemotron_router.post("/orquestrador/{plano_id}/rejeitar", response_model=OrquestradorPlanoResponse)
async def orquestrador_rejeitar_plano(
    plano_id: int,
    body: OrquestradorRejeitarRequest,
    principal: AgentesControle,
    container: ContainerDep,
    orquestrador: Annotated[MultiAgentOrchestrator, Depends(get_orquestrador)],
) -> OrquestradorPlanoResponse:
    """Rejeita um plano que estava aguardando aprovação humana."""
    try:
        autor = body.autor or container.auth.describe(principal)[0]
        plano = await orquestrador.rejeitar_plano(plano_id, autor, body.motivo)

        return OrquestradorPlanoResponse(
            plano_id=plano.id,
            missao_id=plano.missao_id,
            objetivo=plano.objetivo,
            versao=plano.versao,
            estado=plano.estado.value,
            tarefas=[
                {
                    "id": t.id,
                    "tarefa_id": t.tarefa_id,
                    "papel": t.papel.value,
                    "objetivo": t.objetivo,
                    "dependencias": list(t.dependencias),
                    "estado": t.estado.value,
                }
                for t in orquestrador._repo.listar_tarefas_plano(plano.id)
            ],
            criado_em=plano.criado_em.isoformat(),
        )

    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro ao rejeitar plano",
        ) from e


@nemotron_router.post("/orquestrador/{plano_id}/cancelar", response_model=OrquestradorPlanoResponse)
async def orquestrador_cancelar_plano(
    plano_id: int,
    body: OrquestradorCancelarRequest,
    principal: AgentesControle,
    container: ContainerDep,
    orquestrador: Annotated[MultiAgentOrchestrator, Depends(get_orquestrador)],
) -> OrquestradorPlanoResponse:
    """Cancela um plano em andamento."""
    try:
        plano = orquestrador.cancelar_plano(plano_id, body.autor or container.auth.describe(principal)[0], body.motivo)

        return OrquestradorPlanoResponse(
            plano_id=plano.id,
            missao_id=plano.missao_id,
            objetivo=plano.objetivo,
            versao=plano.versao,
            estado=plano.estado.value,
            tarefas=[
                {
                    "id": t.id,
                    "tarefa_id": t.tarefa_id,
                    "papel": t.papel.value,
                    "objetivo": t.objetivo,
                    "dependencias": list(t.dependencias),
                    "estado": t.estado.value,
                }
                for t in orquestrador._repo.listar_tarefas_plano(plano.id)
            ],
            criado_em=plano.criado_em.isoformat(),
        )

    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro ao cancelar plano",
        ) from e


@nemotron_router.get("/orquestrador/{plano_id}/status", response_model=OrquestradorStatusResponse)
def orquestrador_status(
    plano_id: int,
    _: AgentesRead,
    container: ContainerDep,
    orquestrador: Annotated[MultiAgentOrchestrator, Depends(get_orquestrador)],
) -> OrquestradorStatusResponse:
    """Retorna status consolidado do plano multiagente."""
    try:
        status_dict = orquestrador.obter_status(plano_id)
        return OrquestradorStatusResponse(**status_dict)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro ao obter status",
        ) from e


@nemotron_router.post("/orquestrador/recuperar")
async def orquestrador_recuperar(
    _: AgentesControle,
    container: ContainerDep,
    orquestrador: Annotated[MultiAgentOrchestrator, Depends(get_orquestrador)],
) -> dict[str, Any]:
    """Recupera planos interrompidos após reinicialização do sistema."""
    try:
        recuperados = await orquestrador.recuperar_planos_interrompidos()
        return {
            "recuperados": len(recuperados),
            "planos": [
                {
                    "plano_id": p.id,
                    "missao_id": p.missao_id,
                    "estado_anterior": p.estado.value,
                }
                for p in recuperados
            ],
        }
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Erro na recuperação: {e}",
        ) from e
