"""Testes do cliente Nemotron NIM (regressão e integração)."""

from __future__ import annotations

import asyncio
from datetime import UTC
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from charles_core.domain.errors import ValidationFailedError
from charles_core.domain.nemotron import (
    ContextoNemotron,
    NemotronAuthError,
    NemotronNetworkError,
    NemotronNotFoundError,
    NemotronRateLimitError,
    NemotronServerError,
    NemotronTimeoutError,
    NemotronUnavailableError,
    RespostaNemotron,
    SolicitacaoNemotron,
    TipoFerramentaNemotron,
)
from charles_core.infrastructure.nemotron_client import (
    CircuitState,
    NemotronDemoClient,
    NemotronNIMClient,
    criar_cliente_nemotron,
)


class TestNemotronNIMClientSync:
    """Testes do caminho síncrono (usa asyncio.run internamente)."""

    @pytest.fixture
    def client(self) -> NemotronNIMClient:
        return NemotronNIMClient(api_key="test-key-fake")

    def test_processar_chamadas_sucessivas_sem_erro_event_loop(self, client: NemotronNIMClient) -> None:
        """Regressão: múltiplas chamadas síncronas não devem falhar com 'Event loop is closed'."""
        with patch.object(client, "_montar_mensagens") as mock_montar:
            mock_montar.return_value = [{"role": "user", "content": "test"}]

            mock_shared_client = AsyncMock()
            mock_response = MagicMock()
            mock_response.json.return_value = {"choices": [{"message": {"content": "Resposta teste"}}]}
            mock_response.raise_for_status = MagicMock()
            mock_response.is_success = True
            mock_shared_client.post = AsyncMock(return_value=mock_response)

            client._client = mock_shared_client

            resp1 = client.processar(SolicitacaoNemotron(mensagem="Teste 1", contexto=ContextoNemotron()))
            assert isinstance(resp1, RespostaNemotron)

            resp2 = client.processar(SolicitacaoNemotron(mensagem="Teste 2", contexto=ContextoNemotron()))
            assert isinstance(resp2, RespostaNemotron)

            resp3 = client.processar(SolicitacaoNemotron(mensagem="Teste 3", contexto=ContextoNemotron()))
            assert isinstance(resp3, RespostaNemotron)

            assert mock_shared_client.post.call_count == 3

    def test_processar_erro_http_500(self, client: NemotronNIMClient) -> None:
        """Erro HTTP 500 deve levantar NemotronServerError após retries."""
        with patch.object(client, "_montar_mensagens") as mock_montar:
            mock_montar.return_value = [{"role": "user", "content": "test"}]

            mock_shared_client = AsyncMock()
            mock_response = MagicMock()
            mock_response.status_code = 500
            mock_response.text = "Internal Server Error"
            mock_response.is_success = False
            mock_shared_client.post = AsyncMock(return_value=mock_response)
            mock_shared_client.aclose = AsyncMock()

            client._client = mock_shared_client
            client._max_retries = 0

            with pytest.raises(NemotronServerError) as exc_info:
                client.processar(SolicitacaoNemotron(mensagem="Teste erro", contexto=ContextoNemotron()))

            assert exc_info.value.status_code == 500

    def test_processar_timeout(self, client: NemotronNIMClient) -> None:
        """Timeout deve levantar NemotronTimeoutError."""
        with patch.object(client, "_montar_mensagens") as mock_montar:
            mock_montar.return_value = [{"role": "user", "content": "test"}]

            mock_shared_client = AsyncMock()
            mock_shared_client.post = AsyncMock(side_effect=httpx.TimeoutException("Timeout"))
            mock_shared_client.aclose = AsyncMock()

            client._client = mock_shared_client
            client._max_retries = 0

            with pytest.raises(NemotronTimeoutError, match="Timeout"):
                client.processar(SolicitacaoNemotron(mensagem="Teste timeout", contexto=ContextoNemotron()))

    def test_processar_erro_rede(self, client: NemotronNIMClient) -> None:
        """Erro de conexão deve levantar NemotronNetworkError."""
        with patch.object(client, "_montar_mensagens") as mock_montar:
            mock_montar.return_value = [{"role": "user", "content": "test"}]

            mock_shared_client = AsyncMock()
            mock_shared_client.post = AsyncMock(side_effect=httpx.ConnectError("Connection refused"))
            mock_shared_client.aclose = AsyncMock()

            client._client = mock_shared_client
            client._max_retries = 0

            with pytest.raises(NemotronNetworkError, match="Erro de rede"):
                client.processar(SolicitacaoNemotron(mensagem="Teste rede", contexto=ContextoNemotron()))


class TestNemotronNIMClientAsync:
    """Testes do caminho assíncrono (reaproveitamento de conexão)."""

    @pytest.fixture
    def client(self) -> NemotronNIMClient:
        return NemotronNIMClient(api_key="test-key-fake")

    @pytest.mark.asyncio
    async def test_processar_async_reaproveita_conexao(self, client: NemotronNIMClient) -> None:
        """Caminho assíncrono deve reaproveitar o mesmo cliente httpx."""
        with patch.object(client, "_montar_mensagens") as mock_montar:
            mock_montar.return_value = [{"role": "user", "content": "test"}]

            mock_shared_client = AsyncMock()
            mock_response = MagicMock()
            mock_response.json.return_value = {"choices": [{"message": {"content": "Resposta async"}}]}
            mock_response.raise_for_status = MagicMock()
            mock_response.is_success = True
            mock_shared_client.post = AsyncMock(return_value=mock_response)

            client._client = mock_shared_client

            resp1 = await client.processar_async(SolicitacaoNemotron(mensagem="Async 1", contexto=ContextoNemotron()))
            assert isinstance(resp1, RespostaNemotron)

            resp2 = await client.processar_async(SolicitacaoNemotron(mensagem="Async 2", contexto=ContextoNemotron()))
            assert isinstance(resp2, RespostaNemotron)

            assert mock_shared_client.post.call_count == 2

    @pytest.mark.asyncio
    async def test_aclose_fecha_cliente_compartilhado(self, client: NemotronNIMClient) -> None:
        """aclose() deve fechar o cliente compartilhado."""
        mock_shared_client = AsyncMock()
        client._client = mock_shared_client

        await client.aclose()

        mock_shared_client.aclose.assert_called_once()
        assert client._client is None

    @pytest.mark.asyncio
    async def test_aclose_idempotente(self, client: NemotronNIMClient) -> None:
        """Chamar aclose() múltiplas vezes não deve falhar."""
        await client.aclose()
        await client.aclose()
        assert client._client is None

    @pytest.mark.asyncio
    async def test_retry_em_rate_limit_429(self, client: NemotronNIMClient) -> None:
        """Deve fazer retry em HTTP 429 com Retry-After."""
        with patch.object(client, "_montar_mensagens") as mock_montar:
            mock_montar.return_value = [{"role": "user", "content": "test"}]

            mock_shared_client = AsyncMock()

            response_429 = MagicMock()
            response_429.status_code = 429
            response_429.headers = {"Retry-After": "1"}
            response_429.text = "Rate limited"
            response_429.is_success = False

            response_ok = MagicMock()
            response_ok.json.return_value = {"choices": [{"message": {"content": "OK após retry"}}]}
            response_ok.raise_for_status = MagicMock()
            response_ok.is_success = True

            mock_shared_client.post = AsyncMock(side_effect=[response_429, response_ok])

            client._client = mock_shared_client
            client._max_retries = 2
            client._backoff_base = 0.01

            resp = await client.processar_async(SolicitacaoNemotron(mensagem="Teste 429", contexto=ContextoNemotron()))

            assert isinstance(resp, RespostaNemotron)
            assert "OK após retry" in resp.texto
            assert mock_shared_client.post.call_count == 2

    @pytest.mark.asyncio
    async def test_retry_em_500_com_backoff(self, client: NemotronNIMClient) -> None:
        """Deve fazer retry em HTTP 5xx com backoff exponencial."""
        with patch.object(client, "_montar_mensagens") as mock_montar:
            mock_montar.return_value = [{"role": "user", "content": "test"}]

            mock_shared_client = AsyncMock()

            response_500 = MagicMock()
            response_500.status_code = 503
            response_500.text = "Service Unavailable"
            response_500.is_success = False

            response_ok = MagicMock()
            response_ok.json.return_value = {"choices": [{"message": {"content": "OK após 500"}}]}
            response_ok.raise_for_status = MagicMock()
            response_ok.is_success = True

            mock_shared_client.post = AsyncMock(side_effect=[response_500, response_ok])

            client._client = mock_shared_client
            client._max_retries = 2
            client._backoff_base = 0.01
            client._backoff_jitter = 0.0

            resp = await client.processar_async(SolicitacaoNemotron(mensagem="Teste 500", contexto=ContextoNemotron()))

            assert isinstance(resp, RespostaNemotron)
            assert "OK após 500" in resp.texto
            assert mock_shared_client.post.call_count == 2

    @pytest.mark.asyncio
    async def test_nao_retry_em_401(self, client: NemotronNIMClient) -> None:
        """Não deve fazer retry em HTTP 401 (auth error)."""
        with patch.object(client, "_montar_mensagens") as mock_montar:
            mock_montar.return_value = [{"role": "user", "content": "test"}]

            mock_shared_client = AsyncMock()

            response_401 = MagicMock()
            response_401.status_code = 401
            response_401.text = "Unauthorized"
            response_401.is_success = False

            mock_shared_client.post = AsyncMock(return_value=response_401)

            client._client = mock_shared_client
            client._max_retries = 3

            with pytest.raises(NemotronAuthError) as exc_info:
                await client.processar_async(SolicitacaoNemotron(mensagem="Teste 401", contexto=ContextoNemotron()))

            assert exc_info.value.status_code == 401
            assert mock_shared_client.post.call_count == 1

    @pytest.mark.asyncio
    async def test_nao_retry_em_404(self, client: NemotronNIMClient) -> None:
        """Não deve fazer retry em HTTP 404."""
        with patch.object(client, "_montar_mensagens") as mock_montar:
            mock_montar.return_value = [{"role": "user", "content": "test"}]

            mock_shared_client = AsyncMock()

            response_404 = MagicMock()
            response_404.status_code = 404
            response_404.text = "Not Found"
            response_404.is_success = False

            mock_shared_client.post = AsyncMock(return_value=response_404)

            client._client = mock_shared_client
            client._max_retries = 3

            with pytest.raises(NemotronNotFoundError):
                await client.processar_async(SolicitacaoNemotron(mensagem="Teste 404", contexto=ContextoNemotron()))

            assert mock_shared_client.post.call_count == 1


class TestNemotronCircuitBreaker:
    """Testes do Circuit Breaker."""

    @pytest.fixture
    def client(self) -> NemotronNIMClient:
        return NemotronNIMClient(
            api_key="test-key-fake",
            circuit_breaker_threshold=3,
            circuit_breaker_timeout_seconds=60.0,
        )

    @pytest.mark.asyncio
    async def test_circuit_breaker_abre_apos_threshold(self, client: NemotronNIMClient) -> None:
        """Circuit breaker deve abrir após threshold de falhas."""
        with patch.object(client, "_montar_mensagens") as mock_montar:
            mock_montar.return_value = [{"role": "user", "content": "test"}]

            mock_shared_client = AsyncMock()
            response_500 = MagicMock()
            response_500.status_code = 500
            response_500.text = "Internal Error"
            response_500.is_success = False
            mock_shared_client.post = AsyncMock(return_value=response_500)

            client._client = mock_shared_client
            client._max_retries = 0

            for i in range(3):
                with pytest.raises(NemotronServerError):
                    await client.processar_async(
                        SolicitacaoNemotron(mensagem=f"Teste {i}", contexto=ContextoNemotron())
                    )

            assert client.circuit_breaker_state == CircuitState.OPEN

    @pytest.mark.asyncio
    async def test_circuit_breaker_bloqueia_requisicoes(self, client: NemotronNIMClient) -> None:
        """Circuit breaker OPEN deve bloquear novas requisições."""
        with patch.object(client, "_montar_mensagens") as mock_montar:
            mock_montar.return_value = [{"role": "user", "content": "test"}]

            mock_shared_client = AsyncMock()
            response_500 = MagicMock()
            response_500.status_code = 500
            response_500.text = "Internal Error"
            response_500.is_success = False
            mock_shared_client.post = AsyncMock(return_value=response_500)

            client._client = mock_shared_client
            client._max_retries = 0

            for _ in range(3):
                with pytest.raises(NemotronServerError):
                    await client.processar_async(
                        SolicitacaoNemotron(mensagem="Teste", contexto=ContextoNemotron())
                    )

            with pytest.raises(NemotronUnavailableError, match="Circuit breaker OPEN"):
                await client.processar_async(
                    SolicitacaoNemotron(mensagem="Teste bloqueado", contexto=ContextoNemotron())
                )

            assert mock_shared_client.post.call_count == 3

    @pytest.mark.asyncio
    async def test_circuit_breaker_half_open_apos_timeout(self, client: NemotronNIMClient) -> None:
        """Circuit breaker deve ir para HALF_OPEN após timeout."""
        with patch.object(client, "_montar_mensagens") as mock_montar:
            mock_montar.return_value = [{"role": "user", "content": "test"}]

            mock_shared_client = AsyncMock()
            response_500 = MagicMock()
            response_500.status_code = 500
            response_500.text = "Internal Error"
            response_500.is_success = False
            mock_shared_client.post = AsyncMock(return_value=response_500)

            client._client = mock_shared_client
            client._max_retries = 0
            client._circuit_breaker.timeout_seconds = 0.01

            for _ in range(3):
                with pytest.raises(NemotronServerError):
                    await client.processar_async(SolicitacaoNemotron(mensagem="Teste", contexto=ContextoNemotron()))

            assert client.circuit_breaker_state == CircuitState.OPEN

            await asyncio.sleep(0.02)

            assert client.circuit_breaker_state == CircuitState.HALF_OPEN

            response_ok = MagicMock()
            response_ok.json.return_value = {"choices": [{"message": {"content": "OK"}}]}
            response_ok.raise_for_status = MagicMock()
            response_ok.is_success = True
            mock_shared_client.post = AsyncMock(return_value=response_ok)

            resp = await client.processar_async(
    SolicitacaoNemotron(mensagem="Teste recovery", contexto=ContextoNemotron())
)
            assert isinstance(resp, RespostaNemotron)
            assert client.circuit_breaker_state == CircuitState.CLOSED


class TestNemotronConcurrencyControl:
    """Testes de controle de concorrência."""

    @pytest.fixture
    def client(self) -> NemotronNIMClient:
        return NemotronNIMClient(
            api_key="test-key-fake",
            max_concurrent_requests=2,
        )

    @pytest.mark.asyncio
    async def test_semaphore_limita_concorrencia(self, client: NemotronNIMClient) -> None:
        """Semaphore deve limitar requisições concorrentes."""
        with patch.object(client, "_montar_mensagens") as mock_montar:
            mock_montar.return_value = [{"role": "user", "content": "test"}]

            mock_shared_client = AsyncMock()

            async def slow_response(*args, **kwargs):
                await asyncio.sleep(0.1)
                resp = MagicMock()
                resp.json.return_value = {"choices": [{"message": {"content": "OK"}}]}
                resp.raise_for_status = MagicMock()
                resp.is_success = True
                return resp

            mock_shared_client.post = AsyncMock(side_effect=slow_response)

            client._client = mock_shared_client
            client._max_retries = 0

            tasks = [
                client.processar_async(SolicitacaoNemotron(mensagem=f"Teste {i}", contexto=ContextoNemotron()))
                for i in range(4)
            ]

            resultados = await asyncio.gather(*tasks)

            assert len(resultados) == 4
            assert all(isinstance(r, RespostaNemotron) for r in resultados)


class TestNemotronMetrics:
    """Testes de métricas."""

    @pytest.fixture
    def client(self) -> NemotronNIMClient:
        return NemotronNIMClient(api_key="test-key-fake")

    @pytest.mark.asyncio
    async def test_metrics_contabilizam_chamadas(self, client: NemotronNIMClient) -> None:
        """Métricas devem contabilizar chamadas e sucessos."""
        with patch.object(client, "_montar_mensagens") as mock_montar:
            mock_montar.return_value = [{"role": "user", "content": "test"}]

            mock_shared_client = AsyncMock()
            response_ok = MagicMock()
            response_ok.json.return_value = {"choices": [{"message": {"content": "OK"}}]}
            response_ok.raise_for_status = MagicMock()
            response_ok.is_success = True
            mock_shared_client.post = AsyncMock(return_value=response_ok)

            client._client = mock_shared_client
            client._max_retries = 0

            await client.processar_async(SolicitacaoNemotron(mensagem="Teste 1", contexto=ContextoNemotron()))
            await client.processar_async(SolicitacaoNemotron(mensagem="Teste 2", contexto=ContextoNemotron()))

            stats = client.get_metrics()

            assert stats["total_calls"] == 2
            assert stats["successful_calls"] == 2
            assert stats["failed_calls"] == 0
            assert stats["success_rate"] == 1.0

    @pytest.mark.asyncio
    async def test_metrics_contabilizam_erros(self, client: NemotronNIMClient) -> None:
        """Métricas devem contabilizar erros por tipo."""
        with patch.object(client, "_montar_mensagens") as mock_montar:
            mock_montar.return_value = [{"role": "user", "content": "test"}]

            mock_shared_client = AsyncMock()

            response_429 = MagicMock()
            response_429.status_code = 429
            response_429.headers = {"Retry-After": "1"}
            response_429.text = "Rate limited"
            response_429.is_success = False

            response_500 = MagicMock()
            response_500.status_code = 500
            response_500.text = "Server Error"
            response_500.is_success = False

            mock_shared_client.post = AsyncMock(side_effect=[response_429, response_500])

            client._client = mock_shared_client
            client._max_retries = 0

            with pytest.raises(NemotronRateLimitError):
                await client.processar_async(SolicitacaoNemotron(mensagem="Teste 429", contexto=ContextoNemotron()))

            with pytest.raises(NemotronServerError):
                await client.processar_async(SolicitacaoNemotron(mensagem="Teste 500", contexto=ContextoNemotron()))

            stats = client.get_metrics()

            assert stats["total_calls"] == 2
            assert stats["successful_calls"] == 0
            assert stats["failed_calls"] == 2
            assert stats["rate_limit_errors"] == 1
            assert stats["server_errors"] == 1

    @pytest.mark.asyncio
    async def test_metrics_circuit_breaker_open(self, client: NemotronNIMClient) -> None:
        """Métricas devem contabilizar circuit breaker open."""
        with patch.object(client, "_montar_mensagens") as mock_montar:
            mock_montar.return_value = [{"role": "user", "content": "test"}]

            mock_shared_client = AsyncMock()
            response_500 = MagicMock()
            response_500.status_code = 500
            response_500.text = "Server Error"
            response_500.is_success = False
            mock_shared_client.post = AsyncMock(return_value=response_500)

            client._client = mock_shared_client
            client._max_retries = 0
            client._circuit_breaker.failure_threshold = 2

            for _ in range(2):
                with pytest.raises(NemotronServerError):
                    await client.processar_async(SolicitacaoNemotron(mensagem="Teste", contexto=ContextoNemotron()))

            with pytest.raises(NemotronUnavailableError):
                await client.processar_async(SolicitacaoNemotron(mensagem="Bloqueado", contexto=ContextoNemotron()))

            stats = client.get_metrics()

            assert stats["circuit_breaker_open_count"] == 1
            assert stats["circuit_breaker_state"] == "open"


class TestNemotronDemoClient:
    """Testes do cliente de demonstração."""

    def test_processar_retorna_resposta_valida(self) -> None:
        client = NemotronDemoClient()
        resp = client.processar(SolicitacaoNemotron(mensagem="Olá", contexto=ContextoNemotron()))
        assert isinstance(resp, RespostaNemotron)
        assert resp.texto
        assert resp.metadados.get("demo") is True

    def test_processar_plano(self) -> None:
        client = NemotronDemoClient()
        resp = client.processar(SolicitacaoNemotron(mensagem="Crie um plano", contexto=ContextoNemotron()))
        assert resp.plano_proposto is not None
        assert len(resp.plano_proposto.passos) > 0
        assert resp.requer_aprovacao_humana is True

    def test_processar_estado(self) -> None:
        client = NemotronDemoClient()
        resp = client.processar(SolicitacaoNemotron(mensagem="Qual o estado?", contexto=ContextoNemotron()))
        assert len(resp.chamadas_ferramenta) == 1
        assert resp.chamadas_ferramenta[0].ferramenta == TipoFerramentaNemotron.CONSULTAR_ESTADO

    def test_demo_client_tem_circuit_breaker_e_metrics(self) -> None:
        """Cliente demo deve ter circuit breaker e métricas (para consistência de interface)."""
        client = NemotronDemoClient()

        assert hasattr(client, "circuit_breaker_state")
        assert hasattr(client, "get_metrics")
        assert client.circuit_breaker_state == CircuitState.CLOSED

        stats = client.get_metrics()
        assert "total_calls" in stats
        assert stats["circuit_breaker_state"] == "closed"


class TestCriarClienteNemotron:
    """Testes da factory."""

    def test_criar_demo(self) -> None:
        client = criar_cliente_nemotron(demo=True)
        assert isinstance(client, NemotronDemoClient)

    def test_criar_nim_sem_api_key(self) -> None:
        client = criar_cliente_nemotron(demo=False, api_key=None)
        assert isinstance(client, NemotronNIMClient)
        assert client.disponivel is False

    def test_criar_nim_com_api_key(self) -> None:
        client = criar_cliente_nemotron(demo=False, api_key="test-key")
        assert isinstance(client, NemotronNIMClient)
        assert client.disponivel is True

    def test_criar_nim_com_modelos_permitidos(self) -> None:
        client = criar_cliente_nemotron(
            demo=False,
            api_key="test-key",
            modelo="nvidia/nemotron-3-ultra",
            modelos_permitidos=("nvidia/nemotron-3-ultra",),
        )
        assert client._modelo == "nvidia/nemotron-3-ultra"

    def test_criar_nim_com_config_resiliencia(self) -> None:
        """Factory deve aceitar parâmetros de resiliência."""
        client = criar_cliente_nemotron(
            demo=False,
            api_key="test-key",
            max_retries=5,
            backoff_base_seconds=2.0,
            backoff_max_seconds=60.0,
            backoff_jitter=0.2,
            circuit_breaker_threshold=10,
            circuit_breaker_timeout_seconds=60.0,
            max_concurrent_requests=10,
            timeout_seconds=120.0,
        )

        assert client._max_retries == 5
        assert client._backoff_base == 2.0
        assert client._backoff_max == 60.0
        assert client._backoff_jitter == 0.2
        assert client._circuit_breaker.failure_threshold == 10
        assert client._circuit_breaker.timeout_seconds == 60.0
        assert client._max_concurrent == 10
        assert client._request_timeout == 120.0


class TestNemotronNIMClientCancelamento:
    """Testes de cancelamento e limpeza."""

    @pytest.mark.asyncio
    async def test_cancelamento_durante_requisicao(self) -> None:
        """Requisição cancelada deve limpar recursos."""
        client = NemotronNIMClient(api_key="test-key")

        async def _cancelar() -> None:
            mock_client = AsyncMock()
            mock_client.post = AsyncMock(side_effect=asyncio.CancelledError())
            client._client = mock_client

            with pytest.raises(asyncio.CancelledError):
                await client.processar_async(SolicitacaoNemotron(mensagem="Teste", contexto=ContextoNemotron()))

        await _cancelar()
        assert client._client is not None

        await client.aclose()
        assert client._client is None


class TestNemotronNIMClientValidacaoModelo:
    """Testes de validação de modelo na construção."""

    def test_modelo_invalido_levanta_erro(self) -> None:
        with pytest.raises(ValidationFailedError, match="Modelo Nemotron não permitido"):
            NemotronNIMClient(
                modelo="invalido/modelo",
                api_key="test",
                modelos_permitidos=("nvidia/nemotron-3-ultra",),
            )

    def test_modelo_nao_permitido_levanta_erro(self) -> None:
        with pytest.raises(ValidationFailedError, match="Modelo Nemotron não permitido"):
            NemotronNIMClient(
                modelo="nvidia/nemotron-outro",
                api_key="test",
                modelos_permitidos=("nvidia/nemotron-3-ultra",),
            )

    def test_modelo_permitido_funciona(self) -> None:
        client = NemotronNIMClient(
            modelo="nvidia/nemotron-3-ultra",
            api_key="test",
            modelos_permitidos=("nvidia/nemotron-3-ultra", "nvidia/nemotron-outro"),
        )
        assert client._modelo == "nvidia/nemotron-3-ultra"


class TestParseRetryAfter:
    """Testes do parser de Retry-After."""

    def test_retry_after_segundos(self) -> None:
        from charles_core.infrastructure.nemotron_client import parse_retry_after
        assert parse_retry_after("60") == 60.0
        assert parse_retry_after(" 120 ") == 120.0
        assert parse_retry_after("0") == 0.0

    def test_retry_after_data_http(self) -> None:
        from datetime import datetime, timedelta

        from charles_core.infrastructure.nemotron_client import parse_retry_after

        future = datetime.now(UTC) + timedelta(seconds=30)
        http_date = future.strftime("%a, %d %b %Y %H:%M:%S GMT")
        result = parse_retry_after(http_date)
        assert result is not None
        assert 25 <= result <= 35

    def test_retry_after_invalido(self) -> None:
        from charles_core.infrastructure.nemotron_client import parse_retry_after
        assert parse_retry_after(None) is None
        assert parse_retry_after("") is None
        assert parse_retry_after("invalid") is None
        assert parse_retry_after("-1") is None


class TestClassifyHttpError:
    """Testes de classificação de erros HTTP."""

    def test_classify_429(self) -> None:
        from charles_core.infrastructure.nemotron_client import classify_http_error
        assert classify_http_error(429) == NemotronRateLimitError

    def test_classify_401(self) -> None:
        from charles_core.infrastructure.nemotron_client import classify_http_error
        assert classify_http_error(401) == NemotronAuthError

    def test_classify_403(self) -> None:
        from charles_core.infrastructure.nemotron_client import classify_http_error
        assert classify_http_error(403) == NemotronAuthError

    def test_classify_404(self) -> None:
        from charles_core.infrastructure.nemotron_client import classify_http_error
        assert classify_http_error(404) == NemotronNotFoundError

    def test_classify_500(self) -> None:
        from charles_core.infrastructure.nemotron_client import classify_http_error
        assert classify_http_error(500) == NemotronServerError

    def test_classify_503(self) -> None:
        from charles_core.infrastructure.nemotron_client import classify_http_error
        assert classify_http_error(503) == NemotronServerError

    def test_classify_400(self) -> None:
        from charles_core.infrastructure.nemotron_client import classify_http_error
        assert classify_http_error(400) == NemotronUnavailableError


class TestIsRetryableError:
    """Testes de classificação de erro recuperável."""

    def test_rate_limit_retryable(self) -> None:
        from charles_core.domain.nemotron import NemotronRateLimitError
        from charles_core.infrastructure.nemotron_client import is_retryable_error
        assert is_retryable_error(NemotronRateLimitError("rate limit")) is True

    def test_server_error_retryable(self) -> None:
        from charles_core.domain.nemotron import NemotronServerError
        from charles_core.infrastructure.nemotron_client import is_retryable_error
        assert is_retryable_error(NemotronServerError("server error", 500)) is True

    def test_timeout_retryable(self) -> None:
        from charles_core.domain.nemotron import NemotronTimeoutError
        from charles_core.infrastructure.nemotron_client import is_retryable_error
        assert is_retryable_error(NemotronTimeoutError("timeout")) is True

    def test_network_error_retryable(self) -> None:
        from charles_core.domain.nemotron import NemotronNetworkError
        from charles_core.infrastructure.nemotron_client import is_retryable_error
        assert is_retryable_error(NemotronNetworkError("network error")) is True

    def test_auth_error_not_retryable(self) -> None:
        from charles_core.domain.nemotron import NemotronAuthError
        from charles_core.infrastructure.nemotron_client import is_retryable_error
        assert is_retryable_error(NemotronAuthError("auth error", 401)) is False

    def test_not_found_not_retryable(self) -> None:
        from charles_core.domain.nemotron import NemotronNotFoundError
        from charles_core.infrastructure.nemotron_client import is_retryable_error
        assert is_retryable_error(NemotronNotFoundError("not found")) is False

    def test_validation_error_not_retryable(self) -> None:
        from charles_core.domain.nemotron import NemotronValidationError
        from charles_core.infrastructure.nemotron_client import is_retryable_error
        assert is_retryable_error(NemotronValidationError("validation error")) is False
