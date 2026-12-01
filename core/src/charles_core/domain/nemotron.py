"""Nemotron integration: domínio puro para orquestração com NeMo Agent Toolkit.

O Nemotron participa da inteligência do Charles:
- Interpretar solicitações do usuário
- Consultar o contexto autorizado
- Propor planos
- Coordenar atividades e agentes dentro das permissões
- Utilizar ferramentas autorizadas
- Acompanhar resultados e explicar falhas
- Auxiliar a execução das missões e a revisão do trabalho

O modelo NÃO substitui o código responsável por autenticação, autorização, estados,
auditoria, limites, persistência ou parada de emergência.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any


class TipoFerramentaNemotron(StrEnum):
    """Ferramentas que o Nemotron pode invocar (todas passam pelas validações do Charles)."""

    LER_CONTEXTO = "ler_contexto"  # Lê arquivos, busca, caixa-preta, auditoria
    PROPOR_PLANO = "propor_plano"  # Cria plano de passos para missão/agente
    COORDENAR_AGENTES = "coordenar_agentes"  # Inicia/pausa/retoma agentes via Oficina
    EXECUTAR_FERRAMENTA = "executar_ferramenta"  # Invoca ferramenta da paleta (com aprovação)
    CONSULTAR_ESTADO = "consultar_estado"  # Estado de agentes, missões, controle
    GERAR_RELATORIO = "gerar_relatorio"  # Relatório de entrega, placar, resumo
    EXPLICAR_FALHA = "explicar_falha"  # Análise de causa raiz de erro/pausa


@dataclass(frozen=True, slots=True)
class ContextoNemotron:
    """Contexto autorizado que o Nemotron pode consultar (já sanitizado)."""

    agente_selecionado: str | None = None
    missao_selecionada: int | None = None
    arquivos_recentes: tuple[str, ...] = ()
    decisoes_pendentes: int = 0
    missoes_ativas: int = 0
    alertas_criticos: int = 0
    janela_execucao: str | None = None
    modo_foco: bool = False


@dataclass(frozen=True, slots=True)
class PlanoProposto:
    """Plano proposto pelo Nemotron (precisa de aprovação do Daniel)."""

    passos: tuple[str, ...]
    estimativa_acoes: int
    estimativa_minutos: int
    riscos_identificados: tuple[str, ...]
    requer_aprovacao: bool = True


@dataclass(frozen=True, slots=True)
class ChamadaFerramenta:
    """Uma chamada de ferramenta solicitada pelo Nemotron."""

    ferramenta: TipoFerramentaNemotron
    argumentos: dict[str, Any]
    requer_aprovacao: bool
    descricao: str


@dataclass(frozen=True, slots=True)
class RespostaNemotron:
    """Resposta estruturada do Nemotron."""

    texto: str
    chamadas_ferramenta: tuple[ChamadaFerramenta, ...] = ()
    plano_proposto: PlanoProposto | None = None
    requer_aprovacao_humana: bool = False
    metadados: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class SolicitacaoNemotron:
    """Solicitação enviada ao Nemotron."""

    mensagem: str
    contexto: ContextoNemotron
    historico_recente: tuple[str, ...] = ()
    ferramentas_disponiveis: tuple[TipoFerramentaNemotron, ...] = ()
    timestamp: datetime = field(default_factory=datetime.now)


class NemotronError(Exception):
    """Erro na comunicação com o Nemotron."""

    def __init__(self, mensagem: str, recuperavel: bool = True) -> None:
        super().__init__(mensagem)
        self.recuperavel = recuperavel


class NemotronUnavailableError(NemotronError):
    """Nemotron não disponível (rede, API, quota)."""

    def __init__(self, mensagem: str) -> None:
        super().__init__(mensagem, recuperavel=True)


class NemotronValidationError(NemotronError):
    """Resposta do Nemotron inválida ou fora de política."""

    def __init__(self, mensagem: str) -> None:
        super().__init__(mensagem, recuperavel=False)


class NemotronRateLimitError(NemotronError):
    """Rate limit excedido (HTTP 429)."""

    def __init__(self, mensagem: str, retry_after: float | None = None) -> None:
        super().__init__(mensagem, recuperavel=True)
        self.retry_after = retry_after


class NemotronAuthError(NemotronError):
    """Erro de autenticação/autorização (HTTP 401, 403)."""

    def __init__(self, mensagem: str, status_code: int) -> None:
        super().__init__(mensagem, recuperavel=False)
        self.status_code = status_code


class NemotronNotFoundError(NemotronError):
    """Recurso/modelo não encontrado (HTTP 404)."""

    def __init__(self, mensagem: str) -> None:
        super().__init__(mensagem, recuperavel=False)


class NemotronServerError(NemotronError):
    """Erro do servidor remoto (HTTP 5xx)."""

    def __init__(self, mensagem: str, status_code: int) -> None:
        super().__init__(mensagem, recuperavel=True)
        self.status_code = status_code


class NemotronTimeoutError(NemotronError):
    """Timeout de conexão ou leitura."""

    def __init__(self, mensagem: str) -> None:
        super().__init__(mensagem, recuperavel=True)


class NemotronNetworkError(NemotronError):
    """Erro de rede/DNS/conectividade."""

    def __init__(self, mensagem: str) -> None:
        super().__init__(mensagem, recuperavel=True)


def validar_resposta_nemotron(resposta: RespostaNemotron, ferramentas_permitidas: set[TipoFerramentaNemotron]) -> None:
    """Valida que a resposta do Nemotron respeita as ferramentas permitidas."""
    for chamada in resposta.chamadas_ferramenta:
        if chamada.ferramenta not in ferramentas_permitidas:
            raise NemotronValidationError(f"Ferramenta não permitida: {chamada.ferramenta}")
        if not chamada.descricao:
            raise NemotronValidationError("Chamada de ferramenta sem descrição")
    if resposta.plano_proposto is not None:
        if not resposta.plano_proposto.passos:
            raise NemotronValidationError("Plano proposto sem passos")
        if resposta.plano_proposto.estimativa_acoes <= 0:
            raise NemotronValidationError("Estimativa de ações inválida")


FERRAMENTAS_PADRAO: tuple[TipoFerramentaNemotron, ...] = (
    TipoFerramentaNemotron.LER_CONTEXTO,
    TipoFerramentaNemotron.CONSULTAR_ESTADO,
    TipoFerramentaNemotron.PROPOR_PLANO,
)

FERRAMENTAS_OFICINA: tuple[TipoFerramentaNemotron, ...] = (
    *FERRAMENTAS_PADRAO,
    TipoFerramentaNemotron.COORDENAR_AGENTES,
    TipoFerramentaNemotron.EXECUTAR_FERRAMENTA,
)

FERRAMENTAS_MISSAO: tuple[TipoFerramentaNemotron, ...] = (
    *FERRAMENTAS_PADRAO,
    TipoFerramentaNemotron.COORDENAR_AGENTES,
    TipoFerramentaNemotron.GERAR_RELATORIO,
    TipoFerramentaNemotron.EXPLICAR_FALHA,
)
