"""Testes do cliente Nemotron NIM (regressão e integração)."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from charles_core.domain.errors import ValidationFailedError
from charles_core.domain.nemotron import (
    ContextoNemotron,
    NemotronUnavailableError,
    RespostaNemotron,
    SolicitacaoNemotron,
    TipoFerramentaNemotron,
)
from charles_core.infrastructure.nemotron_client import (
    NemotronDemoClient,
    NemotronNIMClient,
    criar_cliente_nemotron,
)


class TestNemotronNIMClientSync:
    """Testes do caminho síncrono (regressão: Event loop is closed)."""

    @pytest.fixture
    def client(self) -> NemotronNIMClient:
        return NemotronNIMClient(api_key="test-key-fake")

    def test_processar_chamadas_sucessivas_sem_erro_event_loop(self, client: NemotronNIMClient) -> None:
        """Regressão: múltiplas chamadas síncronas não devem falhar com 'Event loop is closed'."""
        with (
            patch.object(client, "_montar_mensagens") as mock_montar,
            patch("httpx.AsyncClient") as mock_async_client_class,
        ):
            mock_montar.return_value = [{"role": "user", "content": "test"}]

            # Mock do cliente temporário
            mock_temp_client = AsyncMock()
            mock_response = MagicMock()
            mock_response.json.return_value = {"choices": [{"message": {"content": "Resposta teste"}}]}
            mock_response.raise_for_status = MagicMock()
            mock_temp_client.post = AsyncMock(return_value=mock_response)
            mock_temp_client.aclose = AsyncMock()
            mock_async_client_class.return_value = mock_temp_client

            # Primeira chamada
            resp1 = client.processar(SolicitacaoNemotron(mensagem="Teste 1", contexto=ContextoNemotron()))
            assert isinstance(resp1, RespostaNemotron)

            # Segunda chamada - antes falhava com "Event loop is closed"
            resp2 = client.processar(SolicitacaoNemotron(mensagem="Teste 2", contexto=ContextoNemotron()))
            assert isinstance(resp2, RespostaNemotron)

            # Terceira chamada
            resp3 = client.processar(SolicitacaoNemotron(mensagem="Teste 3", contexto=ContextoNemotron()))
            assert isinstance(resp3, RespostaNemotron)

            # Verifica que cliente temporário foi criado e fechado 3 vezes
            assert mock_async_client_class.call_count == 3
            assert mock_temp_client.aclose.call_count == 3

    def test_processar_fecha_cliente_temporario_em_erro(self, client: NemotronNIMClient) -> None:
        """Cliente temporário deve ser fechado mesmo quando há erro."""
        with (
            patch.object(client, "_montar_mensagens") as mock_montar,
            patch("httpx.AsyncClient") as mock_async_client_class,
        ):
            mock_montar.return_value = [{"role": "user", "content": "test"}]

            mock_temp_client = AsyncMock()
            mock_temp_client.post = AsyncMock(
                side_effect=httpx.HTTPStatusError("Error", request=MagicMock(), response=MagicMock(status_code=500))
            )
            mock_temp_client.aclose = AsyncMock()
            mock_async_client_class.return_value = mock_temp_client

            with pytest.raises(NemotronUnavailableError):
                client.processar(SolicitacaoNemotron(mensagem="Teste erro", contexto=ContextoNemotron()))

            # Cliente ainda deve ter sido fechado
            mock_temp_client.aclose.assert_called_once()

    def test_processar_timeout_fecha_cliente(self, client: NemotronNIMClient) -> None:
        """Cliente temporário deve ser fechado em timeout."""
        with (
            patch.object(client, "_montar_mensagens") as mock_montar,
            patch("httpx.AsyncClient") as mock_async_client_class,
        ):
            mock_montar.return_value = [{"role": "user", "content": "test"}]

            mock_temp_client = AsyncMock()
            mock_temp_client.post = AsyncMock(side_effect=httpx.TimeoutException("Timeout"))
            mock_temp_client.aclose = AsyncMock()
            mock_async_client_class.return_value = mock_temp_client

            with pytest.raises(NemotronUnavailableError, match="Timeout"):
                client.processar(SolicitacaoNemotron(mensagem="Teste timeout", contexto=ContextoNemotron()))

            mock_temp_client.aclose.assert_called_once()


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

            # Mock do cliente compartilhado
            mock_shared_client = AsyncMock()
            mock_response = MagicMock()
            mock_response.json.return_value = {"choices": [{"message": {"content": "Resposta async"}}]}
            mock_response.raise_for_status = MagicMock()
            mock_shared_client.post = AsyncMock(return_value=mock_response)

            # Injeta o cliente mockado
            client._client = mock_shared_client

            # Primeira chamada
            resp1 = await client.processar_async(SolicitacaoNemotron(mensagem="Async 1", contexto=ContextoNemotron()))
            assert isinstance(resp1, RespostaNemotron)

            # Segunda chamada - deve usar o mesmo cliente
            resp2 = await client.processar_async(SolicitacaoNemotron(mensagem="Async 2", contexto=ContextoNemotron()))
            assert isinstance(resp2, RespostaNemotron)

            # Cliente compartilhado deve ter sido usado 2 vezes, não recriado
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
        await client.aclose()  # Não deve levantar exceção
        assert client._client is None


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
        # Cliente compartilhado permanece para reuso (não é fechado automaticamente em cancelamento)
        assert client._client is not None

        # Limpeza manual
        await client.aclose()
        assert client._client is None


class TestNemotronNIMClientValidacaoModelo:
    """Testes de validação de modelo na construção."""

    def test_modelo_invalido_levanta_erro(self) -> None:
        # Validação de lista permitida vem antes da validação de prefixo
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
