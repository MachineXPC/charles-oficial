"""Cliente Nemotron via NVIDIA NIM API (integração real).

Usa a API NIM diretamente via httpx — integração real e validada com NVIDIA Nemotron.
Não depende do NeMo Agent Toolkit (deprecated since Oct 2026).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass

import httpx

from charles_core.application.ports import NemotronClient
from charles_core.domain.modelos_nemotron import validar_modelo_nemotron
from charles_core.domain.nemotron import (
    ChamadaFerramenta,
    NemotronUnavailableError,
    PlanoProposto,
    RespostaNemotron,
    SolicitacaoNemotron,
    TipoFerramentaNemotron,
    validar_resposta_nemotron,
)

log = logging.getLogger(__name__)

MODELO_PADRAO = "nvidia/nemotron-3-ultra-550b-a55b"
NIM_BASE_URL = "https://integrate.api.nvidia.com/v1"
TIMEOUT_PADRAO = 60.0
MAX_TOKENS = 4096


@dataclass
class _MensagemNIM:
    role: str
    content: str


class NemotronNIMClient:
    """Cliente Nemotron usando NVIDIA NIM API diretamente."""

    def __init__(
        self,
        modelo: str = MODELO_PADRAO,
        api_key: str | None = None,
        base_url: str = NIM_BASE_URL,
        timeout: float = TIMEOUT_PADRAO,
        max_tokens: int = MAX_TOKENS,
        modelos_permitidos: tuple[str, ...] = (),
    ) -> None:
        if modelos_permitidos:
            self._modelo = validar_modelo_nemotron(modelo, modelos_permitidos)
        else:
            self._modelo = modelo
        self._api_key = api_key or os.environ.get("NVIDIA_API_KEY")
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._max_tokens = max_tokens
        self._client: httpx.AsyncClient | None = None
        self._disponivel = bool(self._api_key)

    @property
    def disponivel(self) -> bool:
        return self._disponivel

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self._base_url,
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                },
                timeout=httpx.Timeout(self._timeout, connect=10.0),
                follow_redirects=False,
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def processar(self, solicitacao: SolicitacaoNemotron) -> RespostaNemotron:
        """Processa uma solicitação síncrona (para compatibilidade).

        Cria um cliente httpx temporário para cada chamada síncrona para evitar
        problemas de event loop fechado quando asyncio.run() é chamado múltiplas vezes.
        """

        async def _run() -> RespostaNemotron:
            # Cria cliente temporário para esta chamada
            temp_client = httpx.AsyncClient(
                base_url=self._base_url,
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                },
                timeout=httpx.Timeout(self._timeout, connect=10.0),
                follow_redirects=False,
            )
            try:
                messages = self._montar_mensagens(solicitacao)

                payload = {
                    "model": self._modelo,
                    "messages": messages,
                    "max_tokens": self._max_tokens,
                    "temperature": 0.3,
                    "top_p": 0.9,
                    "stream": False,
                }

                response = await temp_client.post("/chat/completions", json=payload)
                response.raise_for_status()

                data = response.json()
                texto = data["choices"][0]["message"]["content"]

                return self._processar_resposta_texto(texto, solicitacao)

            except httpx.HTTPStatusError as e:
                log.error("Erro HTTP NIM: %s - %s", e.response.status_code, e.response.text)
                raise NemotronUnavailableError(f"Erro da API NIM: {e.response.status_code}") from e
            except httpx.TimeoutException as e:
                log.error("Timeout na API NIM")
                raise NemotronUnavailableError("Timeout na API NIM") from e
            except Exception as e:
                log.exception("Erro ao processar solicitação no Nemotron")
                raise NemotronUnavailableError(f"Erro na execução: {e}") from e
            finally:
                await temp_client.aclose()

        return asyncio.run(_run())

    async def processar_async(self, solicitacao: SolicitacaoNemotron) -> RespostaNemotron:
        """Processa uma solicitação assíncrona."""
        return await self._processar_async(solicitacao)

    async def _processar_async(self, solicitacao: SolicitacaoNemotron) -> RespostaNemotron:
        if not self._disponivel:
            raise NemotronUnavailableError("NVIDIA_API_KEY não configurada")

        client = await self._get_client()

        try:
            messages = self._montar_mensagens(solicitacao)

            payload = {
                "model": self._modelo,
                "messages": messages,
                "max_tokens": self._max_tokens,
                "temperature": 0.3,
                "top_p": 0.9,
                "stream": False,
            }

            response = await client.post("/chat/completions", json=payload)
            response.raise_for_status()

            data = response.json()
            texto = data["choices"][0]["message"]["content"]

            return self._processar_resposta_texto(texto, solicitacao)

        except httpx.HTTPStatusError as e:
            log.error("Erro HTTP NIM: %s - %s", e.response.status_code, e.response.text)
            raise NemotronUnavailableError(f"Erro da API NIM: {e.response.status_code}") from e
        except httpx.TimeoutException as e:
            log.error("Timeout na API NIM")
            raise NemotronUnavailableError("Timeout na API NIM") from e
        except Exception as e:
            log.exception("Erro ao processar solicitação no Nemotron")
            raise NemotronUnavailableError(f"Erro na execução: {e}") from e

    async def processar_stream_async(self, solicitacao: SolicitacaoNemotron) -> AsyncIterator[RespostaNemotron]:
        """Processa com streaming real via httpx (async generator)."""
        if not self._disponivel:
            raise NemotronUnavailableError("NVIDIA_API_KEY não configurada")

        client = await self._get_client()

        try:
            messages = self._montar_mensagens(solicitacao)

            payload = {
                "model": self._modelo,
                "messages": messages,
                "max_tokens": self._max_tokens,
                "temperature": 0.3,
                "top_p": 0.9,
                "stream": True,
            }

            async with client.stream("POST", "/chat/completions", json=payload) as response:
                response.raise_for_status()

                buffer = ""
                async for chunk in response.aiter_text():
                    buffer += chunk
                    # Processa cada linha do stream SSE
                    for line in buffer.split("\n"):
                        if line.startswith("data: "):
                            data_str = line[6:]  # remove "data: "
                            if data_str.strip() == "[DONE]":
                                return
                            try:
                                data = json.loads(data_str)
                                delta = data.get("choices", [{}])[0].get("delta", {})
                                content = delta.get("content", "")
                                if content:
                                    # Para streaming, retorna RespostaNemotron parcial
                                    # O consumidor deve acumular o texto
                                    yield RespostaNemotron(
                                        texto=content,
                                        metadados={"modelo": self._modelo, "stream_delta": True},
                                    )
                            except json.JSONDecodeError:
                                continue
                        # Mantém linhas incompletas no buffer
                    # Reconstroi buffer com última linha potencialmente incompleta
                    lines = buffer.split("\n")
                    buffer = lines[-1] if lines else ""

        except httpx.HTTPStatusError as e:
            log.error("Erro HTTP NIM streaming: %s - %s", e.response.status_code, e.response.text)
            raise NemotronUnavailableError(f"Erro da API NIM: {e.response.status_code}") from e
        except httpx.TimeoutException as e:
            log.error("Timeout na API NIM streaming")
            raise NemotronUnavailableError("Timeout na API NIM") from e
        except Exception as e:
            log.exception("Erro ao processar streaming no Nemotron")
            raise NemotronUnavailableError(f"Erro na execução: {e}") from e

    def processar_stream(self, solicitacao: SolicitacaoNemotron) -> Sequence[RespostaNemotron]:
        """Processa com streaming (versão síncrona - executa async e coleta resultados)."""

        async def _collect() -> list[RespostaNemotron]:
            resultados: list[RespostaNemotron] = []
            async for resp in self.processar_stream_async(solicitacao):
                resultados.append(resp)
            return resultados

        return asyncio.run(_collect())

    def _montar_mensagens(self, solicitacao: SolicitacaoNemotron) -> list[dict[str, str]]:
        """Monta as mensagens para a API NIM (formato OpenAI-compatible)."""
        system_prompt = self._montar_system_prompt(solicitacao)

        mensagens: list[dict[str, str]] = [
            {"role": "system", "content": system_prompt},
        ]

        # Adiciona histórico recente se houver
        for msg in solicitacao.historico_recente[-6:]:  # últimas 6 mensagens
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
                # JSON inválido — usa texto original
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
        # Procura por { ... } balanceado
        inicio = texto.find("{")
        if inicio == -1:
            return None

        # Procura o } correspondente
        profundidade = 0
        for i, char in enumerate(texto[inicio:], inicio):
            if char == "{":
                profundidade += 1
            elif char == "}":
                profundidade -= 1
                if profundidade == 0:
                    return texto[inicio : i + 1]
        return None

    def processar_resposta_texto(self, texto: str, solicitacao: SolicitacaoNemotron) -> RespostaNemotron:
        """Processa o texto de resposta do modelo e extrai JSON estruturado (método público)."""
        return self._processar_resposta_texto(texto, solicitacao)


class NemotronDemoClient:
    """Cliente de demonstração para testes sem API real."""

    def __init__(self) -> None:
        self._disponivel = True

    @property
    def disponivel(self) -> bool:
        return True

    async def aclose(self) -> None:
        pass

    async def processar_async(self, solicitacao: SolicitacaoNemotron) -> RespostaNemotron:
        """Processa uma solicitação assíncrona (para demo, delega ao síncrono)."""
        return self.processar(solicitacao)

    def processar(self, solicitacao: SolicitacaoNemotron) -> RespostaNemotron:
        """Resposta simulada determinística para demo."""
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
        """Demo: processa texto simples (delega ao processar síncrono)."""
        return self.processar(solicitacao)

    def processar_stream(self, solicitacao: SolicitacaoNemotron) -> Sequence[RespostaNemotron]:
        return [self.processar(solicitacao)]

    async def processar_stream_async(self, solicitacao: SolicitacaoNemotron) -> AsyncIterator[RespostaNemotron]:
        """Demo: simula streaming dividindo a resposta em chunks."""
        resp = self.processar(solicitacao)
        # Simula streaming dividindo o texto em palavras
        palavras = resp.texto.split()
        buffer = ""
        for palavra in palavras:
            buffer += palavra + " "
            yield RespostaNemotron(
                texto=palavra + " ",
                metadados={"demo": True, "modelo": "demo", "stream_delta": True, "acumulado": buffer},
            )
            await asyncio.sleep(0.01)  # Simula latência de rede


def criar_cliente_nemotron(
    demo: bool = False,
    modelo: str = MODELO_PADRAO,
    api_key: str | None = None,
    base_url: str = NIM_BASE_URL,
    modelos_permitidos: tuple[str, ...] = (),
) -> NemotronClient:
    """Factory para criar o cliente apropriado."""
    if demo:
        return NemotronDemoClient()  # type: ignore[return-value]
    return NemotronNIMClient(modelo=modelo, api_key=api_key, base_url=base_url, modelos_permitidos=modelos_permitidos)  # type: ignore[return-value]
