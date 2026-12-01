"""Cliente Nemotron via NVIDIA NIM API (integração real).

Usa a API NIM diretamente via httpx — integração real e validada com NVIDIA Nemotron.
Não depende do NeMo Agent Toolkit (deprecated since Oct 2026).

Inclui resiliência completa:
- Classificação de erros tipados
- Retry-After (segundos e data HTTP)
- Exponential backoff com jitter
- Circuit breaker (CLOSED, OPEN, HALF_OPEN)
- Controle de concorrência (semaphore)
- Métricas de observabilidade
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import random
import time
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from enum import Enum
from typing import Any, cast

import httpx

from charles_core.application.ports import NemotronClient
from charles_core.domain.modelos_nemotron import validar_modelo_nemotron
from charles_core.domain.nemotron import (
    ChamadaFerramenta,
    NemotronAuthError,
    NemotronError,
    NemotronNetworkError,
    NemotronNotFoundError,
    NemotronRateLimitError,
    NemotronServerError,
    NemotronTimeoutError,
    NemotronUnavailableError,
    NemotronValidationError,
    PlanoProposto,
    RespostaNemotron,
    SolicitacaoNemotron,
    TipoFerramentaNemotron,
    validar_resposta_nemotron,
)

log = logging.getLogger(__name__)

# Type alias para todos os possíveis erros Nemotron
NemotronErrorType = (
    NemotronRateLimitError
    | NemotronAuthError
    | NemotronNotFoundError
    | NemotronServerError
    | NemotronTimeoutError
    | NemotronNetworkError
    | NemotronUnavailableError
    | NemotronValidationError
)

MODELO_PADRAO = "nvidia/nemotron-3-ultra-550b-a55b"
NIM_BASE_URL = "https://integrate.api.nvidia.com/v1"
TIMEOUT_PADRAO = 60.0
MAX_TOKENS = 4096


# ============================================================================
# Circuit Breaker
# ============================================================================

class CircuitState(Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass
class CircuitBreaker:
    """Circuit breaker com três estados: CLOSED, OPEN, HALF_OPEN."""

    failure_threshold: int = 5
    timeout_seconds: float = 30.0
    _state: CircuitState = field(default=CircuitState.CLOSED, init=False)
    _failure_count: int = field(default=0, init=False)
    _last_failure_time: float = field(default=0.0, init=False)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False)

    @property
    def state(self) -> CircuitState:
        return self._state

    def _check_state_transition(self) -> None:
        """Verifica transições de estado baseadas no tempo."""
        if (
            self._state == CircuitState.OPEN
            and time.monotonic() - self._last_failure_time >= self.timeout_seconds
        ):
            self._state = CircuitState.HALF_OPEN
            log.info("Circuit breaker: OPEN -> HALF_OPEN")

    async def record_success(self) -> None:
        """Registra sucesso - reseta contador se estava em HALF_OPEN."""
        async with self._lock:
            if self._state == CircuitState.HALF_OPEN:
                self._state = CircuitState.CLOSED
                self._failure_count = 0
                log.info("Circuit breaker: HALF_OPEN -> CLOSED (success)")
            elif self._state == CircuitState.CLOSED:
                self._failure_count = 0

    async def record_failure(self) -> None:
        """Registra falha - pode abrir o circuito."""
        async with self._lock:
            self._check_state_transition()
            self._failure_count += 1
            self._last_failure_time = time.monotonic()

            if self._state == CircuitState.HALF_OPEN:
                self._state = CircuitState.OPEN
                log.warning("Circuit breaker: HALF_OPEN -> OPEN (failure)")
            elif self._state == CircuitState.CLOSED and self._failure_count >= self.failure_threshold:
                self._state = CircuitState.OPEN
                log.warning(f"Circuit breaker: CLOSED -> OPEN (threshold reached: {self._failure_count})")

    async def can_execute(self) -> bool:
        """Verifica se pode executar a requisição."""
        async with self._lock:
            self._check_state_transition()
            return self._state != CircuitState.OPEN

    def get_state(self) -> CircuitState:
        """Retorna estado atual (para métricas)."""
        self._check_state_transition()
        return self._state


# ============================================================================
# Métricas
# ============================================================================

@dataclass
class NemotronMetrics:
    """Métricas de observabilidade do cliente Nemotron."""

    total_calls: int = 0
    successful_calls: int = 0
    failed_calls: int = 0
    rate_limit_errors: int = 0
    timeout_errors: int = 0
    auth_errors: int = 0
    server_errors: int = 0
    network_errors: int = 0
    total_retry_wait_seconds: float = 0.0
    total_response_time_seconds: float = 0.0
    circuit_breaker_open_count: int = 0
    last_call_time: float | None = None
    last_error: str | None = None
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False)

    async def record_call_start(self) -> None:
        async with self._lock:
            self.total_calls += 1
            self.last_call_time = time.monotonic()

    async def record_success(self, response_time: float) -> None:
        async with self._lock:
            self.successful_calls += 1
            self.total_response_time_seconds += response_time

    async def record_failure(self, error_type: str, response_time: float) -> None:
        async with self._lock:
            self.failed_calls += 1
            self.total_response_time_seconds += response_time
            self.last_error = error_type
            if error_type == "rate_limit":
                self.rate_limit_errors += 1
            elif error_type == "timeout":
                self.timeout_errors += 1
            elif error_type == "auth":
                self.auth_errors += 1
            elif error_type == "server":
                self.server_errors += 1
            elif error_type == "network":
                self.network_errors += 1

    async def record_retry_wait(self, wait_seconds: float) -> None:
        async with self._lock:
            self.total_retry_wait_seconds += wait_seconds

    async def record_circuit_breaker_open(self) -> None:
        async with self._lock:
            self.circuit_breaker_open_count += 1

    def get_stats(self) -> dict[str, Any]:
        """Retorna estatísticas atuais."""
        return {
            "total_calls": self.total_calls,
            "successful_calls": self.successful_calls,
            "failed_calls": self.failed_calls,
            "rate_limit_errors": self.rate_limit_errors,
            "timeout_errors": self.timeout_errors,
            "auth_errors": self.auth_errors,
            "server_errors": self.server_errors,
            "network_errors": self.network_errors,
            "total_retry_wait_seconds": round(self.total_retry_wait_seconds, 3),
            "avg_response_time_seconds": round(
                self.total_response_time_seconds / max(1, self.total_calls), 3
            ),
            "circuit_breaker_open_count": self.circuit_breaker_open_count,
            "success_rate": round(
                self.successful_calls / max(1, self.total_calls), 4
            ),
        }


# ============================================================================
# Helpers de Resiliência
# ============================================================================

def parse_retry_after(header_value: str | None) -> float | None:
    """Parse do cabeçalho Retry-After.

    Aceita:
    - Segundos (ex.: "60")
    - Data HTTP (ex.: "Wed, 21 Oct 2015 07:28:00 GMT")

    Retorna segundos até poder tentar novamente, ou None se inválido.
    """
    if not header_value:
        return None

    header_value = header_value.strip()

    # Tenta como segundos
    try:
        seconds = float(header_value)
        if seconds >= 0:
            return min(seconds, 300.0)  # Cap em 5 minutos
    except ValueError:
        pass

    # Tenta como data HTTP
    try:
        retry_date = parsedate_to_datetime(header_value)
        if retry_date.tzinfo is None:
            retry_date = retry_date.replace(tzinfo=UTC)
        now = datetime.now(UTC)
        delta = (retry_date - now).total_seconds()
        if delta > 0:
            return min(delta, 300.0)
    except (ValueError, TypeError):
        pass

    return None


def classify_http_error(
    status_code: int, response_text: str = ""
) -> type[NemotronErrorType]:
    """Classifica erro HTTP em exceção tipada apropriada."""
    if status_code == 429:
        return NemotronRateLimitError
    if status_code in (401, 403):
        return NemotronAuthError
    if status_code == 404:
        return NemotronNotFoundError
    if 500 <= status_code < 600:
        return NemotronServerError
    return NemotronUnavailableError


def is_retryable_error(exc: Exception) -> bool:
    """Determina se um erro é recuperável (deve tentar retry)."""
    if isinstance(exc, NemotronValidationError):
        return False
    if isinstance(exc, NemotronAuthError):
        return False
    if isinstance(exc, NemotronNotFoundError):
        return False
    if isinstance(exc, NemotronRateLimitError):
        return True
    if isinstance(exc, NemotronServerError):
        return True
    if isinstance(exc, NemotronTimeoutError):
        return True
    if isinstance(exc, NemotronNetworkError):
        return True
    if isinstance(exc, NemotronUnavailableError):
        return exc.recuperavel
    return False


# ============================================================================
# Cliente Principal
# ============================================================================

class NemotronNIMClient:
    """Cliente Nemotron usando NVIDIA NIM API diretamente com resiliência completa."""

    def __init__(
        self,
        modelo: str = MODELO_PADRAO,
        api_key: str | None = None,
        base_url: str = NIM_BASE_URL,
        timeout: float = TIMEOUT_PADRAO,
        max_tokens: int = MAX_TOKENS,
        modelos_permitidos: tuple[str, ...] = (),
        # Resiliência
        max_retries: int = 3,
        backoff_base_seconds: float = 1.0,
        backoff_max_seconds: float = 30.0,
        backoff_jitter: float = 0.1,
        circuit_breaker_threshold: int = 5,
        circuit_breaker_timeout_seconds: float = 30.0,
        max_concurrent_requests: int = 5,
        timeout_seconds: float = 60.0,
    ) -> None:
        if modelos_permitidos:
            self._modelo = validar_modelo_nemotron(modelo, modelos_permitidos)
        else:
            self._modelo = modelo
        self._api_key = api_key or os.environ.get("NVIDIA_API_KEY")
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._max_tokens = max_tokens

        # Configuração de resiliência
        self._max_retries = max_retries
        self._backoff_base = backoff_base_seconds
        self._backoff_max = backoff_max_seconds
        self._backoff_jitter = backoff_jitter
        self._max_concurrent = max_concurrent_requests
        self._request_timeout = timeout_seconds

        # Componentes de resiliência
        self._circuit_breaker = CircuitBreaker(
            failure_threshold=circuit_breaker_threshold,
            timeout_seconds=circuit_breaker_timeout_seconds,
        )
        self._semaphore = asyncio.Semaphore(max_concurrent_requests)
        self._metrics = NemotronMetrics()

        # Cliente HTTP compartilhado
        self._client: httpx.AsyncClient | None = None
        self._client_lock = asyncio.Lock()
        self._disponivel = bool(self._api_key)

    @property
    def disponivel(self) -> bool:
        return self._disponivel

    @property
    def circuit_breaker_state(self) -> CircuitState:
        return self._circuit_breaker.get_state()

    def get_metrics(self) -> dict[str, Any]:
        """Retorna métricas atuais."""
        stats = self._metrics.get_stats()
        stats["circuit_breaker_state"] = self.circuit_breaker_state.value
        return stats

    async def _get_client(self) -> httpx.AsyncClient:
        """Obtém ou cria o cliente HTTP compartilhado."""
        async with self._client_lock:
            if self._client is None:
                self._client = httpx.AsyncClient(
                    base_url=self._base_url,
                    headers={
                        "Authorization": f"Bearer {self._api_key}",
                        "Content-Type": "application/json",
                    },
                    timeout=httpx.Timeout(self._request_timeout, connect=10.0),
                    follow_redirects=False,
                    limits=httpx.Limits(
                        max_connections=self._max_concurrent,
                        max_keepalive_connections=self._max_concurrent,
                    ),
                )
            return self._client

    async def aclose(self) -> None:
        """Fecha o cliente HTTP compartilhado."""
        async with self._client_lock:
            if self._client is not None:
                await self._client.aclose()
                self._client = None

    def _build_payload(self, messages: list[dict[str, str]], stream: bool = False) -> dict[str, Any]:
        """Constrói payload para a API."""
        return {
            "model": self._modelo,
            "messages": messages,
            "max_tokens": self._max_tokens,
            "temperature": 0.3,
            "top_p": 0.9,
            "stream": stream,
        }

    def _montar_mensagens(self, solicitacao: SolicitacaoNemotron) -> list[dict[str, str]]:
        """Monta as mensagens para a API NIM (formato OpenAI-compatible)."""
        system_prompt = self._montar_system_prompt(solicitacao)

        mensagens: list[dict[str, str]] = [
            {"role": "system", "content": system_prompt},
        ]

        # Adiciona histórico recente se houver (preserva roles)
        for msg in solicitacao.historico_recente[-6:]:
            if msg.startswith("Usuário: "):
                mensagens.append({"role": "user", "content": msg[9:]})
            elif msg.startswith("Nemotron: "):
                mensagens.append({"role": "assistant", "content": msg[10:]})
            else:
                mensagens.append({"role": "user", "content": msg})

        # Mensagem atual
        mensagens.append({"role": "user", "content": solicitacao.mensagem})

        return mensagens

    def _montar_system_prompt(self, solicitacao: SolicitacaoNemotron) -> str:
        """Monta o prompt do sistema com contexto e ferramentas disponíveis."""
        ctx = solicitacao.contexto
        ferramentas = solicitacao.ferramentas_disponiveis or (
            TipoFerramentaNemotron.LER_CONTEXTO,
            TipoFerramentaNemotron.CONSULTAR_ESTADO,
            TipoFerramentaNemotron.PROPOR_PLANO,
        )

        partes = [
            "Você é o Nemotron, assistente de inteligência do Charles V3.",
            "Seu papel: interpretar solicitações, consultar contexto, propor planos, coordenar agentes.",
            "REGRAS OBRIGATÓRIAS:",
            "1. NUNCA decida ações de risco — isso é código determinístico do Charles.",
            "2. NUNCA substitua autenticação, autorização, auditoria, limites, persistência ou parada de emergência.",
            "3. Todas as ferramentas passam pelas validações do Charles (PIN, escopo, aprovação).",
            "4. Só proponha ações dentro das ferramentas disponíveis.",
            "5. Explique falhas e sugira recuperação.",
            "",
            "CONTEXTO ATUAL:",
            f"- Agente selecionado: {ctx.agente_selecionado or 'nenhum'}",
            f"- Missão selecionada: #{ctx.missao_selecionada or 'nenhuma'}",
            f"- Decisões pendentes: {ctx.decisoes_pendentes}",
            f"- Missões ativas: {ctx.missoes_ativas}",
            f"- Alertas críticos: {ctx.alertas_criticos}",
            f"- Janela de execução: {ctx.janela_execucao or 'sempre'}",
            f"- Modo foco: {'ligado' if ctx.modo_foco else 'desligado'}",
            f"- Arquivos recentes: {', '.join(ctx.arquivos_recentes) or 'nenhum'}",
            "",
            "FERRAMENTAS DISPONÍVEIS:",
        ]

        for f in ferramentas:
            partes.append(f"- {f.value}: {self._descricao_ferramenta(f)}")

        partes.extend(
            [
                "",
                "FORMATO DE RESPOSTA (JSON válido):",
                "{",
                '  "texto": "sua resposta em linguagem natural",',
                (
                    '  "chamadas_ferramenta": '
                    '[{"ferramenta": "nome", "argumentos": {}, "requer_aprovacao": true, "descricao": "..."}],'
                ),
                (
                    '  "plano_proposto": '
                    '{"passos": ["..."], "estimativa_acoes": 10, "estimativa_minutos": 30, '
                    '"riscos_identificados": ["..."], "requer_aprovacao": true} | null,'
                ),
                '  "requer_aprovacao_humana": true | false',
                "}",
                "Se não houver chamadas de ferramenta nem plano, envie arrays/null vazios.",
                "NÃO inclua markdown nem texto extra fora do JSON.",
            ]
        )

        return "\n".join(partes)

    def _descricao_ferramenta(self, ferramenta: TipoFerramentaNemotron) -> str:
        descricoes = {
            TipoFerramentaNemotron.LER_CONTEXTO: "Lê arquivos, busca FTS5, caixa-preta, auditoria (sanitizado)",
            TipoFerramentaNemotron.PROPOR_PLANO: "Cria plano de passos estruturado para missão/agente",
            TipoFerramentaNemotron.COORDENAR_AGENTES: "Inicia/pausa/retoma/encerra agentes via Oficina",
            TipoFerramentaNemotron.EXECUTAR_FERRAMENTA: "Invoca ferramenta da paleta (precisa aprovação/PIN)",
            TipoFerramentaNemotron.CONSULTAR_ESTADO: "Lê estado de agentes, missões, controle, uso",
            TipoFerramentaNemotron.GERAR_RELATORIO: "Gera relatório de entrega, placar, resumo da manhã",
            TipoFerramentaNemotron.EXPLICAR_FALHA: "Analisa causa raiz de erro/pausa/estouro",
        }
        return descricoes.get(ferramenta, "Sem descrição")

    def _processar_resposta_texto(self, texto: str, solicitacao: SolicitacaoNemotron) -> RespostaNemotron:
        """Processa o texto de resposta do modelo e extrai JSON estruturado."""
        chamadas: list[ChamadaFerramenta] = []
        plano: PlanoProposto | None = None
        requer_aprovacao = False
        texto_limpo = texto

        # Tenta extrair JSON da resposta
        json_str = self._extrair_json(texto)
        if json_str:
            try:
                dados = json.loads(json_str)
                texto_limpo = dados.get("texto", texto)

                # Processa chamadas de ferramenta
                for fc in dados.get("chamadas_ferramenta", []):
                    try:
                        ferramenta = TipoFerramentaNemotron(fc["ferramenta"])
                        chamadas.append(
                            ChamadaFerramenta(
                                ferramenta=ferramenta,
                                argumentos=fc.get("argumentos", {}),
                                requer_aprovacao=fc.get("requer_aprovacao", True),
                                descricao=fc.get("descricao", ""),
                            )
                        )
                    except (KeyError, ValueError):
                        continue

                # Processa plano proposto
                if pp := dados.get("plano_proposto"):
                    with contextlib.suppress(TypeError, ValueError):
                        plano = PlanoProposto(
                            passos=tuple(pp.get("passos", [])),
                            estimativa_acoes=pp.get("estimativa_acoes", 10),
                            estimativa_minutos=pp.get("estimativa_minutos", 30),
                            riscos_identificados=tuple(pp.get("riscos_identificados", [])),
                            requer_aprovacao=pp.get("requer_aprovacao", True),
                        )

                requer_aprovacao = dados.get("requer_aprovacao_humana", bool(chamadas) or plano is not None)

            except json.JSONDecodeError:
                pass

        resposta = RespostaNemotron(
            texto=texto_limpo,
            chamadas_ferramenta=tuple(chamadas),
            plano_proposto=plano,
            requer_aprovacao_humana=requer_aprovacao,
            metadados={"modelo": self._modelo},
        )

        # Valida contra ferramentas permitidas
        validar_resposta_nemotron(
            resposta,
            set(
                solicitacao.ferramentas_disponiveis
                or (
                    TipoFerramentaNemotron.LER_CONTEXTO,
                    TipoFerramentaNemotron.CONSULTAR_ESTADO,
                    TipoFerramentaNemotron.PROPOR_PLANO,
                )
            ),
        )

        return resposta

    def _extrair_json(self, texto: str) -> str | None:
        """Extrai JSON de uma resposta que pode conter texto extra."""
        inicio = texto.find("{")
        if inicio == -1:
            return None

        profundidade = 0
        for i, char in enumerate(texto[inicio:], inicio):
            if char == "{":
                profundidade += 1
            elif char == "}":
                profundidade -= 1
                if profundidade == 0:
                    return texto[inicio : i + 1]
        return None

    async def _execute_with_resilience(
        self,
        solicitacao: SolicitacaoNemotron,
        stream: bool = False,
    ) -> RespostaNemotron | AsyncIterator[RespostaNemotron]:
        """Executa requisição com resiliência completa (retry, circuit breaker, etc.)."""

        # Verifica circuit breaker
        if not await self._circuit_breaker.can_execute():
            await self._metrics.record_circuit_breaker_open()
            raise NemotronUnavailableError("Circuit breaker OPEN - serviço indisponível")

        # Adquire semaphore para controle de concorrência
        async with self._semaphore:
            client = await self._get_client()
            messages = self._montar_mensagens(solicitacao)
            payload = self._build_payload(messages, stream=stream)

            last_exception: Exception | None = None

            for attempt in range(self._max_retries + 1):
                start_time = time.monotonic()

                try:
                    await self._metrics.record_call_start()

                    if stream:
                        return self._stream_with_resilience(client, payload, solicitacao, start_time, attempt)

                    response = await client.post("/chat/completions", json=payload)
                    response_time = time.monotonic() - start_time

                    # Sucesso HTTP
                    if response.is_success:
                        data = response.json()
                        texto = data["choices"][0]["message"]["content"]
                        await self._metrics.record_success(response_time)
                        await self._circuit_breaker.record_success()
                        return self._processar_resposta_texto(texto, solicitacao)

                    # Erro HTTP - classifica e decide se tenta novamente
                    error_class = classify_http_error(response.status_code, response.text)

                    error: NemotronErrorType
                    if error_class == NemotronRateLimitError:
                        retry_after = parse_retry_after(response.headers.get("Retry-After"))
                        error = NemotronRateLimitError(
                            f"Rate limit excedido: {response.status_code}",
                            retry_after=retry_after,
                        )
                    elif error_class == NemotronAuthError:
                        error = NemotronAuthError(f"Erro de autenticação: {response.status_code}", response.status_code)
                    elif error_class == NemotronNotFoundError:
                        error = NemotronNotFoundError(f"Recurso não encontrado: {response.status_code}")
                    elif error_class == NemotronServerError:
                        error = NemotronServerError(f"Erro do servidor: {response.status_code}", response.status_code)
                    else:
                        error = NemotronUnavailableError(f"Erro HTTP: {response.status_code}")

                    await self._metrics.record_failure(
                        self._classify_error_for_metrics(error), response_time
                    )

                    # Se não é retryable ou última tentativa, falha
                    if not is_retryable_error(error) or attempt >= self._max_retries:
                        await self._circuit_breaker.record_failure()
                        raise error

                    # Calcula wait time
                    wait_time = self._calculate_backoff(attempt, error)
                    if retry_after := getattr(error, "retry_after", None):
                        wait_time = max(wait_time, retry_after)

                    log.warning(
                        "Tentativa %d/%d falhou (%s), aguardando %.2fs antes de retry",
                        attempt + 1, self._max_retries + 1, type(error).__name__, wait_time
                    )

                    await self._metrics.record_retry_wait(wait_time)
                    await asyncio.sleep(wait_time)
                    last_exception = error
                    continue

                except httpx.TimeoutException as e:
                    response_time = time.monotonic() - start_time
                    error = NemotronTimeoutError(f"Timeout na API NIM: {e}")
                    await self._metrics.record_failure("timeout", response_time)

                    if attempt >= self._max_retries:
                        await self._circuit_breaker.record_failure()
                        raise error from None

                    wait_time = self._calculate_backoff(attempt, error)
                    await self._metrics.record_retry_wait(wait_time)
                    await asyncio.sleep(wait_time)
                    last_exception = error
                    continue

                except (httpx.ConnectError, httpx.NetworkError) as e:
                    response_time = time.monotonic() - start_time
                    error = NemotronNetworkError(f"Erro de rede: {e}")
                    await self._metrics.record_failure("network", response_time)

                    if attempt >= self._max_retries:
                        await self._circuit_breaker.record_failure()
                        raise error from None

                    wait_time = self._calculate_backoff(attempt, error)
                    await self._metrics.record_retry_wait(wait_time)
                    await asyncio.sleep(wait_time)
                    last_exception = error
                    continue

                except NemotronError:
                    # Re-raise nossos próprios erros tipados sem modificá-los
                    raise

                except Exception as e:
                    response_time = time.monotonic() - start_time
                    log.exception("Erro inesperado ao processar solicitação no Nemotron")
                    error = NemotronUnavailableError(f"Erro na execução: {e}")
                    await self._metrics.record_failure("unknown", response_time)

                    if attempt >= self._max_retries:
                        await self._circuit_breaker.record_failure()
                        raise error from None

                    wait_time = self._calculate_backoff(attempt, error)
                    await self._metrics.record_retry_wait(wait_time)
                    await asyncio.sleep(wait_time)
                    last_exception = error
                    continue

            # Se chegou aqui, todas as tentativas falharam
            await self._circuit_breaker.record_failure()
            raise last_exception or NemotronUnavailableError("Todas as tentativas falharam")

    def _calculate_backoff(self, attempt: int, error: Exception) -> float:
        """Calcula backoff exponencial com jitter."""
        base = self._backoff_base * (2 ** attempt)
        # Cap no máximo
        wait = min(base, self._backoff_max)
        # Adiciona jitter
        jitter = wait * self._backoff_jitter * random.random()
        return float(wait + jitter)

    def _classify_error_for_metrics(self, error: Exception) -> str:
        """Classifica erro para métricas."""
        if isinstance(error, NemotronRateLimitError):
            return "rate_limit"
        if isinstance(error, NemotronTimeoutError):
            return "timeout"
        if isinstance(error, NemotronAuthError):
            return "auth"
        if isinstance(error, NemotronServerError):
            return "server"
        if isinstance(error, NemotronNetworkError):
            return "network"
        return "unknown"

    async def _stream_with_resilience(
        self,
        client: httpx.AsyncClient,
        payload: dict[str, Any],
        solicitacao: SolicitacaoNemotron,
        start_time: float,
        attempt: int,
    ) -> AsyncIterator[RespostaNemotron]:
        """Streaming com resiliência."""
        last_exception: Exception | None = None

        for stream_attempt in range(self._max_retries + 1):
            try:
                async with client.stream("POST", "/chat/completions", json=payload) as response:
                    if not response.is_success:
                        error_class = classify_http_error(response.status_code)
                        error: NemotronErrorType
                        if error_class == NemotronRateLimitError:
                            retry_after = parse_retry_after(response.headers.get("Retry-After"))
                            error = NemotronRateLimitError(
                                f"Rate limit no streaming: {response.status_code}",
                                retry_after=retry_after,
                            )
                        elif error_class == NemotronAuthError:
                            error = NemotronAuthError(f"Auth error: {response.status_code}", response.status_code)
                        elif error_class == NemotronNotFoundError:
                            error = NemotronNotFoundError(f"Not found: {response.status_code}")
                        elif error_class == NemotronServerError:
                            error = NemotronServerError(f"Server error: {response.status_code}", response.status_code)
                        else:
                            error = NemotronUnavailableError(f"HTTP error: {response.status_code}")

                        if not is_retryable_error(error) or stream_attempt >= self._max_retries:
                            await self._circuit_breaker.record_failure()
                            raise error

                        wait_time = self._calculate_backoff(stream_attempt, error)
                        if hasattr(error, "retry_after") and error.retry_after:
                            wait_time = max(wait_time, error.retry_after)

                        await asyncio.sleep(wait_time)
                        continue

                    response_time = time.monotonic() - start_time
                    await self._metrics.record_success(response_time)
                    await self._circuit_breaker.record_success()

                    buffer = ""
                    async for chunk in response.aiter_text():
                        buffer += chunk
                        for line in buffer.split("\n"):
                            if line.startswith("data: "):
                                data_str = line[6:]
                                if data_str.strip() == "[DONE]":
                                    return
                                try:
                                    data = json.loads(data_str)
                                    delta = data.get("choices", [{}])[0].get("delta", {})
                                    content = delta.get("content", "")
                                    if content:
                                        yield RespostaNemotron(
                                            texto=content,
                                            metadados={"modelo": self._modelo, "stream_delta": True},
                                        )
                                except json.JSONDecodeError:
                                    continue
                        lines = buffer.split("\n")
                        buffer = lines[-1] if lines else ""
                    return

            except httpx.TimeoutException as e:
                error = NemotronTimeoutError(f"Timeout no streaming: {e}")
            except (httpx.ConnectError, httpx.NetworkError) as e:
                error = NemotronNetworkError(f"Erro de rede no streaming: {e}")
            except Exception as e:
                log.exception("Erro no streaming")
                error = NemotronUnavailableError(f"Erro no streaming: {e}")

            if not is_retryable_error(error) or stream_attempt >= self._max_retries:
                await self._circuit_breaker.record_failure()
                raise error

            wait_time = self._calculate_backoff(stream_attempt, error)
            await asyncio.sleep(wait_time)
            last_exception = error

        await self._circuit_breaker.record_failure()
        raise last_exception or NemotronUnavailableError("Streaming falhou após todas as tentativas")

    # ========================================================================
    # Interface Pública
    # ========================================================================

    def processar(self, solicitacao: SolicitacaoNemotron) -> RespostaNemotron:
        """Processa uma solicitação síncrona (compatibilidade)."""
        async def _run() -> RespostaNemotron:
            result = await self._execute_with_resilience(solicitacao, stream=False)
            return cast(RespostaNemotron, result)
        return asyncio.run(_run())

    async def processar_async(self, solicitacao: SolicitacaoNemotron) -> RespostaNemotron:
        """Processa uma solicitação assíncrona."""
        result = await self._execute_with_resilience(solicitacao, stream=False)
        return cast(RespostaNemotron, result)

    async def processar_stream_async(self, solicitacao: SolicitacaoNemotron) -> AsyncIterator[RespostaNemotron]:
        """Processa com streaming real via httpx (async generator)."""
        iterator = cast(
            AsyncIterator[RespostaNemotron],
            self._execute_with_resilience(solicitacao, stream=True),
        )
        async for chunk in iterator:
            yield chunk

    def processar_stream(self, solicitacao: SolicitacaoNemotron) -> Sequence[RespostaNemotron]:
        """Processa com streaming (versão síncrona - executa async e coleta resultados)."""
        async def _collect() -> list[RespostaNemotron]:
            resultados: list[RespostaNemotron] = []
            async for resp in self.processar_stream_async(solicitacao):
                resultados.append(resp)
            return resultados
        return asyncio.run(_collect())

    def processar_resposta_texto(self, texto: str, solicitacao: SolicitacaoNemotron) -> RespostaNemotron:
        """Processa o texto de resposta do modelo e extrai JSON estruturado (método público)."""
        return self._processar_resposta_texto(texto, solicitacao)


# ============================================================================
# Cliente Demo (inalterado)
# ============================================================================

class NemotronDemoClient:
    """Cliente de demonstração para testes sem API real."""

    def __init__(self) -> None:
        self._disponivel = True
        self._circuit_breaker = CircuitBreaker()
        self._semaphore = asyncio.Semaphore(5)
        self._metrics = NemotronMetrics()

    @property
    def disponivel(self) -> bool:
        return True

    @property
    def circuit_breaker_state(self) -> CircuitState:
        return self._circuit_breaker.get_state()

    def get_metrics(self) -> dict[str, Any]:
        stats = self._metrics.get_stats()
        stats["circuit_breaker_state"] = self.circuit_breaker_state.value
        return stats

    async def aclose(self) -> None:
        pass

    async def processar_async(self, solicitacao: SolicitacaoNemotron) -> RespostaNemotron:
        return self.processar(solicitacao)

    def processar(self, solicitacao: SolicitacaoNemotron) -> RespostaNemotron:
        msg = solicitacao.mensagem.lower()

        if "plano" in msg or "planejar" in msg:
            return RespostaNemotron(
                texto="Propus um plano de 3 passos para a missão. Cada passo será validado antes da execução.",
                plano_proposto=PlanoProposto(
                    passos=(
                        "Analisar o repositório e identificar arquivos relevantes",
                        "Implementar a funcionalidade solicitada com testes",
                        "Executar verificações (lint, tipo, testes) e gerar relatório",
                    ),
                    estimativa_acoes=15,
                    estimativa_minutos=20,
                    riscos_identificados=("Modificação de arquivos de produção",),
                    requer_aprovacao=True,
                ),
                requer_aprovacao_humana=True,
                metadados={"demo": True, "modelo": "demo"},
            )

        if "agente" in msg or "iniciar" in msg:
            return RespostaNemotron(
                texto=(
                    "Posso coordenar o agente via Oficina. Preciso saber: qual repositório, qual tarefa e qual escopo?"
                ),
                chamadas_ferramenta=(
                    ChamadaFerramenta(
                        ferramenta=TipoFerramentaNemotron.COORDENAR_AGENTES,
                        argumentos={"acao": "iniciar", "agente": None, "parametros": {}},
                        requer_aprovacao=True,
                        descricao="Iniciar agente na Oficina",
                    ),
                ),
                requer_aprovacao_humana=True,
                metadados={"demo": True, "modelo": "demo"},
            )

        if "estado" in msg or "status" in msg:
            return RespostaNemotron(
                texto="Consultando estado atual dos agentes e missões...",
                chamadas_ferramenta=(
                    ChamadaFerramenta(
                        ferramenta=TipoFerramentaNemotron.CONSULTAR_ESTADO,
                        argumentos={"tipo": "agentes", "filtro": {}},
                        requer_aprovacao=False,
                        descricao="Listar agentes ativos",
                    ),
                ),
                requer_aprovacao_humana=False,
                metadados={"demo": True, "modelo": "demo"},
            )

        return RespostaNemotron(
            texto=f"Entendi: '{solicitacao.mensagem}'. Como posso ajudar no Charles V3? "
            f"Posso propor planos, coordenar agentes, consultar estado, ler contexto ou explicar falhas.",
            metadados={"demo": True, "modelo": "demo"},
        )

    def processar_resposta_texto(self, texto: str, solicitacao: SolicitacaoNemotron) -> RespostaNemotron:
        return self.processar(solicitacao)

    def processar_stream(self, solicitacao: SolicitacaoNemotron) -> Sequence[RespostaNemotron]:
        return [self.processar(solicitacao)]

    async def processar_stream_async(self, solicitacao: SolicitacaoNemotron) -> AsyncIterator[RespostaNemotron]:
        resp = self.processar(solicitacao)
        palavras = resp.texto.split()
        buffer = ""
        for palavra in palavras:
            buffer += palavra + " "
            yield RespostaNemotron(
                texto=palavra + " ",
                metadados={"demo": True, "modelo": "demo", "stream_delta": True, "acumulado": buffer},
            )
            await asyncio.sleep(0.01)


# ============================================================================
# Factory
# ============================================================================

def criar_cliente_nemotron(
    demo: bool = False,
    modelo: str = MODELO_PADRAO,
    api_key: str | None = None,
    base_url: str = NIM_BASE_URL,
    modelos_permitidos: tuple[str, ...] = (),
    max_retries: int = 3,
    backoff_base_seconds: float = 1.0,
    backoff_max_seconds: float = 30.0,
    backoff_jitter: float = 0.1,
    circuit_breaker_threshold: int = 5,
    circuit_breaker_timeout_seconds: float = 30.0,
    max_concurrent_requests: int = 5,
    timeout_seconds: float = 60.0,
) -> NemotronClient:
    """Factory para criar o cliente apropriado."""
    if demo:
        return NemotronDemoClient()  # type: ignore[return-value]
    return NemotronNIMClient(
        modelo=modelo,
        api_key=api_key,
        base_url=base_url,
        modelos_permitidos=modelos_permitidos,
        max_retries=max_retries,
        backoff_base_seconds=backoff_base_seconds,
        backoff_max_seconds=backoff_max_seconds,
        backoff_jitter=backoff_jitter,
        circuit_breaker_threshold=circuit_breaker_threshold,
        circuit_breaker_timeout_seconds=circuit_breaker_timeout_seconds,
        max_concurrent_requests=max_concurrent_requests,
        timeout_seconds=timeout_seconds,
    )  # type: ignore[return-value]
