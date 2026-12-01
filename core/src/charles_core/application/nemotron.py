"""Serviço de execução de ferramentas do Nemotron.

Este serviço recebe as chamadas de ferramenta propostas pelo Nemotron e as executa
usando os serviços reais do Charles, aplicando todas as validações de segurança,
autorização e limites.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ..domain.busca import Fonte
from ..domain.errors import ConflictError, NotFoundError, PermissionDeniedError, ValidationFailedError
from ..domain.ferramentas import SolicitacaoAprovacao, criar_aprovacao
from ..domain.nemotron import (
    ChamadaFerramenta,
    ContextoNemotron,
    NemotronUnavailableError,
    PlanoProposto,
    RespostaNemotron,
    SolicitacaoNemotron,
    TipoFerramentaNemotron,
)
from .agentes import AgentesService
from .barramento import Barramento
from .busca import BuscaService
from .caixa_preta import CaixaPretaService
from .controle import ControleService
from .missoes import MissoesService
from .oficina import OficinaService
from .ports import AprovacaoFerramentaStore, AuditLog, Clock, NemotronClient

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ResultadoFerramenta:
    """Resultado da execução de uma ferramenta."""

    sucesso: bool
    dados: Any = None
    erro: str | None = None


class NemotronExecutor:
    """Executa as ferramentas solicitadas pelo Nemotron.

    Alguns serviços são opcionais (None) para agentes especializados que não precisam deles:
    - Planner/Reviewer: não precisam de oficina, agentes, controle
    - Executor: precisa de todos
    """

    def __init__(
        self,
        agente_selecionado: str | None,
        missao_selecionada: int | None,
        oficina: OficinaService | None,
        missoes: MissoesService,
        agentes: AgentesService | None,
        controle: ControleService | None,
        busca: BuscaService,
        caixa_preta: CaixaPretaService,
        auditoria: AuditLog,
        clock: Clock,
        barramento: Barramento,
        principal: str,  # quem está fazendo a requisição
        aprovacao_store: AprovacaoFerramentaStore,
    ) -> None:
        self._agente_selecionado = agente_selecionado
        self._missao_selecionada = missao_selecionada
        self._oficina = oficina
        self._missoes = missoes
        self._agentes = agentes
        self._controle = controle
        self._busca = busca
        self._caixa_preta = caixa_preta
        self._auditoria = auditoria
        self._clock = clock
        self._barramento = barramento
        self._principal = principal
        self._aprovacao_store = aprovacao_store

    async def executar(self, chamada: ChamadaFerramenta) -> ResultadoFerramenta:
        """Executa uma única chamada de ferramenta."""
        try:
            match chamada.ferramenta:
                case TipoFerramentaNemotron.LER_CONTEXTO:
                    return await self._ler_contexto(chamada.argumentos)
                case TipoFerramentaNemotron.CONSULTAR_ESTADO:
                    return await self._consultar_estado(chamada.argumentos)
                case TipoFerramentaNemotron.PROPOR_PLANO:
                    return await self._propor_plano(chamada.argumentos)
                case TipoFerramentaNemotron.COORDENAR_AGENTES:
                    return await self._coordenar_agentes(chamada.argumentos)
                case TipoFerramentaNemotron.EXECUTAR_FERRAMENTA:
                    return await self._executar_ferramenta_paleta(chamada.argumentos)
                case TipoFerramentaNemotron.GERAR_RELATORIO:
                    return await self._gerar_relatorio(chamada.argumentos)
                case TipoFerramentaNemotron.EXPLICAR_FALHA:
                    return await self._explicar_falha(chamada.argumentos)
                case _:
                    return ResultadoFerramenta(sucesso=False, erro=f"Ferramenta desconhecida: {chamada.ferramenta}")  # type: ignore[unreachable]
        except ValidationFailedError as e:
            return ResultadoFerramenta(sucesso=False, erro=f"Validação: {e}")
        except PermissionDeniedError as e:
            return ResultadoFerramenta(sucesso=False, erro=f"Permissão: {e}")
        except ConflictError as e:
            return ResultadoFerramenta(sucesso=False, erro=f"Conflito: {e}")
        except NotFoundError as e:
            return ResultadoFerramenta(sucesso=False, erro=f"Não encontrado: {e}")
        except Exception as e:
            log.exception("Erro ao executar ferramenta %s", chamada.ferramenta)
            return ResultadoFerramenta(sucesso=False, erro=f"Erro interno: {e}")

    async def _ler_contexto(self, args: dict[str, Any]) -> ResultadoFerramenta:
        """Lê contexto autorizado: busca, caixa-preta, auditoria, arquivos."""
        consulta = args.get("consulta", "")
        fonte = args.get("fonte", "todos")
        limite = args.get("limite", 10)

        if not consulta:
            return ResultadoFerramenta(sucesso=False, erro="Consulta vazia")

        try:
            fontes = set()
            if fonte == "todos":
                fontes = {
                    Fonte.DECISAO,
                    Fonte.MENSAGEM,
                    Fonte.CAIXA_PRETA,
                    Fonte.AUDITORIA,
                    Fonte.NOTA,
                    Fonte.MISSAO,
                }
            else:
                try:
                    fontes = {Fonte(fonte)}
                except ValueError:
                    return ResultadoFerramenta(sucesso=False, erro=f"Fonte inválida: {fonte}")

            resultados = self._busca.buscar(
                consulta,
                painel=True,
                fontes=frozenset(fontes),
                agente=self._agente_selecionado,
                limite=limite,
            )
            dados = [
                {
                    "fonte": r.fonte.value,
                    "ref": r.ref,
                    "trecho": " ".join(t.texto for t in r.trechos),
                    "agente": r.agente,
                    "em": r.em.isoformat() if r.em else None,
                }
                for r in resultados
            ]
            return ResultadoFerramenta(sucesso=True, dados={"resultados": dados, "total": len(dados)})
        except Exception as e:
            return ResultadoFerramenta(sucesso=False, erro=f"Erro na busca: {e}")

    async def _consultar_estado(self, args: dict[str, Any]) -> ResultadoFerramenta:
        """Consulta estado de agentes, missões, controle, uso."""
        tipo = args.get("tipo", "agentes")

        try:
            if tipo == "agentes":
                if self._agentes is None:
                    return ResultadoFerramenta(sucesso=False, erro="Serviço de agentes não disponível para este papel")
                # Use repository to list all agents
                agentes = self._agentes._repo.agentes()
                if self._agente_selecionado:
                    agentes = [a for a in agentes if a.nome == self._agente_selecionado]
                dados = [
                    {
                        "nome": a.nome,
                        "estado": a.estado.value,
                        "modo_permissao": a.modo_permissao,
                        "iniciado_em": a.iniciado_em.isoformat() if a.iniciado_em else None,
                        "atualizado_em": a.atualizado_em.isoformat() if a.atualizado_em else None,
                        "plano": [p.texto for p in a.plano],
                    }
                    for a in agentes
                ]
                return ResultadoFerramenta(sucesso=True, dados={"agentes": dados})

            if tipo == "missoes":
                missoes = self._missoes.listar()
                if self._missao_selecionada:
                    missoes = [m for m in missoes if m.id == self._missao_selecionada]
                missoes_dados: list[dict[str, Any]] = [
                    {
                        "id": m.id,
                        "titulo": m.dados.titulo,
                        "estado": m.estado.value,
                        "agente": m.agente,
                        "prioridade": m.dados.prioridade,
                        "atualizada_em": m.atualizada_em.isoformat() if m.atualizada_em else None,
                    }
                    for m in missoes
                ]
                return ResultadoFerramenta(sucesso=True, dados={"missoes": missoes_dados})

            if tipo == "controle":
                if self._controle is None:
                    return ResultadoFerramenta(sucesso=False, erro="Serviço de controle não disponível para este papel")
                estado_controle = self._controle.estado()
                dados = [
                    {
                        "agente": c.agente,
                        "estado": c.comando.value,
                        "motivo": c.motivo,
                        "em": c.em.isoformat() if c.em else None,
                    }
                    for c in estado_controle.agentes
                ]
                return ResultadoFerramenta(sucesso=True, dados={"controles": dados})

            if tipo == "uso":
                if self._agentes is None:
                    return ResultadoFerramenta(sucesso=False, erro="Serviço de agentes não disponível para este papel")
                # Return active agents count as a simple usage metric
                ativos = self._agentes.ativos()
                return ResultadoFerramenta(sucesso=True, dados={"ativos": ativos})

            return ResultadoFerramenta(sucesso=False, erro=f"Tipo de estado desconhecido: {tipo}")

        except Exception as e:
            return ResultadoFerramenta(sucesso=False, erro=f"Erro ao consultar estado: {e}")

    async def _propor_plano(self, args: dict[str, Any]) -> ResultadoFerramenta:
        """Propõe um plano para uma missão ou agente."""
        objetivo = args.get("objetivo", "")
        passos_sugeridos = args.get("passos_sugeridos", [])
        estimativa_acoes = args.get("estimativa_acoes", 10)
        estimativa_minutos = args.get("estimativa_minutos", 30)

        if not objetivo:
            return ResultadoFerramenta(sucesso=False, erro="Objetivo vazio")

        # Se há missão selecionada, propõe plano para ela
        if self._missao_selecionada:
            try:
                # Verifica se a missão está no estado correto
                m = self._missoes.obter(self._missao_selecionada)
                if m.estado.value not in ("planejando", "aguardando_plano"):
                    return ResultadoFerramenta(
                        sucesso=False, erro=f"Missão #{self._missao_selecionada} não está em estado de planejamento"
                    )
                # O Nemotron sugere, mas o plano real vem do agente via TodoWrite
                # Aqui apenas retornamos a sugestão formatada
                plano = PlanoProposto(
                    passos=tuple(passos_sugeridos)
                    if passos_sugeridos
                    else (
                        "Analisar requisitos e contexto",
                        "Implementar solução",
                        "Testar e validar",
                        "Gerar relatório de entrega",
                    ),
                    estimativa_acoes=estimativa_acoes,
                    estimativa_minutos=estimativa_minutos,
                    riscos_identificados=("Modificação de código de produção",),
                    requer_aprovacao=True,
                )
                return ResultadoFerramenta(sucesso=True, dados={"plano": plano})
            except NotFoundError:
                return ResultadoFerramenta(sucesso=False, erro="Missão não encontrada")

        # Plano genérico para agente
        plano = PlanoProposto(
            passos=tuple(passos_sugeridos)
            if passos_sugeridos
            else (
                "Analisar repositório e identificar arquivos relevantes",
                "Implementar funcionalidade solicitada com testes",
                "Executar verificações (lint, tipo, testes) e gerar relatório",
            ),
            estimativa_acoes=estimativa_acoes,
            estimativa_minutos=estimativa_minutos,
            riscos_identificados=("Modificação de arquivos de produção",),
            requer_aprovacao=True,
        )
        return ResultadoFerramenta(sucesso=True, dados={"plano": plano})

    async def _coordenar_agentes(self, args: dict[str, Any]) -> ResultadoFerramenta:
        """Coordena agentes via Oficina: iniciar, pausar, retomar, encerrar."""
        acao = args.get("acao", "")
        agente = args.get("agente") or self._agente_selecionado
        parametros = args.get("parametros", {})

        if not agente:
            return ResultadoFerramenta(sucesso=False, erro="Nenhum agente especificado")

        # Verifica serviços necessários por ação
        if acao in ("iniciar", "continuar", "interromper") and self._oficina is None:
            return ResultadoFerramenta(
                sucesso=False, erro="Serviço de oficina não disponível para esta ação"
            )
        if acao in ("pausar", "retomar", "encerrar") and self._controle is None:
            return ResultadoFerramenta(
                sucesso=False, erro="Serviço de controle não disponível para esta ação"
            )

        try:
            if acao == "iniciar":
                if self._oficina is None:
                    return ResultadoFerramenta(sucesso=False, erro="Serviço de oficina não disponível")
                repositorio = parametros.get("repositorio")
                tarefa = parametros.get("tarefa")
                escopo = parametros.get("escopo", [])
                travados = parametros.get("travados", [])
                modelo = parametros.get("modelo")
                ensaio = parametros.get("ensaio", False)

                if not repositorio or not tarefa:
                    return ResultadoFerramenta(sucesso=False, erro="Repositório e tarefa são obrigatórios")

                r = self._oficina.iniciar(
                    agente,
                    repositorio,
                    tarefa,
                    self._principal,
                    escopo=escopo,
                    travados=travados,
                    modelo=modelo,
                    ensaio=ensaio,
                )
                return ResultadoFerramenta(
                    sucesso=True,
                    dados={
                        "nome": r.pedido.nome,
                        "branch": r.pedido.branch,
                        "worktree": r.worktree,
                        "ensaio": r.pedido.ensaio,
                    },
                )

            if acao == "continuar":
                if self._oficina is None:
                    return ResultadoFerramenta(sucesso=False, erro="Serviço de oficina não disponível")
                repositorio = parametros.get("repositorio")
                tarefa = parametros.get("tarefa")
                escopo = parametros.get("escopo", [])
                modelo = parametros.get("modelo")
                ensaio = parametros.get("ensaio", False)

                if not repositorio or not tarefa:
                    return ResultadoFerramenta(sucesso=False, erro="Repositório e tarefa são obrigatórios")

                r = self._oficina.continuar(
                    agente, repositorio, tarefa, self._principal, escopo=escopo, modelo=modelo, ensaio=ensaio
                )
                return ResultadoFerramenta(
                    sucesso=True,
                    dados={
                        "nome": r.pedido.nome,
                        "branch": r.pedido.branch,
                        "worktree": r.worktree,
                        "ensaio": r.pedido.ensaio,
                    },
                )

            if acao == "pausar":
                if self._controle is None:
                    return ResultadoFerramenta(sucesso=False, erro="Serviço de controle não disponível")
                motivo = parametros.get("motivo", "Pausado via Nemotron")
                self._controle.parar(agente, self._principal, motivo)
                return ResultadoFerramenta(sucesso=True, dados={"agente": agente, "acao": "pausado"})

            if acao == "retomar":
                if self._controle is None:
                    return ResultadoFerramenta(sucesso=False, erro="Serviço de controle não disponível")
                self._controle.retomar(agente, self._principal)
                return ResultadoFerramenta(sucesso=True, dados={"agente": agente, "acao": "retomado"})

            if acao == "encerrar":
                if self._controle is None:
                    return ResultadoFerramenta(sucesso=False, erro="Serviço de controle não disponível")
                resultado = self._controle.encerrar(agente, self._principal)
                return ResultadoFerramenta(sucesso=resultado.imediato, dados={"agente": agente, "acao": "encerrado"})

            if acao == "interromper":
                if self._oficina is None:
                    return ResultadoFerramenta(sucesso=False, erro="Serviço de oficina não disponível")
                ok = self._oficina.interromper(agente)
                return ResultadoFerramenta(sucesso=ok, dados={"agente": agente, "acao": "interrompido"})

            return ResultadoFerramenta(sucesso=False, erro=f"Ação desconhecida: {acao}")

        except ValidationFailedError as e:
            return ResultadoFerramenta(sucesso=False, erro=f"Validação: {e}")
        except ConflictError as e:
            return ResultadoFerramenta(sucesso=False, erro=f"Conflito: {e}")
        except NotFoundError as e:
            return ResultadoFerramenta(sucesso=False, erro=f"Não encontrado: {e}")

    async def _executar_ferramenta_paleta(self, args: dict[str, Any]) -> ResultadoFerramenta:
        """Executa uma ferramenta da paleta (requer aprovação prévia via PIN).

        Fluxo:
        1. Cria uma solicitação de aprovação pendente
        2. Retorna ID da aprovação para o usuário aprovar via PIN
        3. Após aprovação, a execução real ocorre via endpoint /ferramenta/executar
        """
        ferramenta = args.get("ferramenta", "")
        parametros = args.get("parametros", {})

        if not ferramenta:
            return ResultadoFerramenta(sucesso=False, erro="Nome da ferramenta obrigatório")

        # Cria solicitação de aprovação
        solicitacao = SolicitacaoAprovacao(
            ferramenta=ferramenta,
            argumentos=parametros,
            agente=self._agente_selecionado,
            missao=self._missao_selecionada,
            solicitante=self._principal,
            ttl_segundos=300,  # 5 minutos
        )

        aprovacao = criar_aprovacao(solicitacao, self._clock.now())
        self._aprovacao_store.criar(aprovacao)

        # Auditoria
        self._auditoria.record(
            "ferramenta_aprovacao_criada",
            self._clock.now(),
            None,
            f"{self._principal} solicitou aprovação para ferramenta '{ferramenta}' (ID: {aprovacao.id})",
        )

        return ResultadoFerramenta(
            sucesso=True,
            dados={
                "aprovacao_id": aprovacao.id,
                "ferramenta": ferramenta,
                "parametros": parametros,
                "precisa_aprovacao": True,
                "expira_em": aprovacao.expiracao.isoformat() if aprovacao.expiracao else None,
            },
        )

    async def _gerar_relatorio(self, args: dict[str, Any]) -> ResultadoFerramenta:
        """Gera relatório de entrega, placar ou resumo da manhã."""
        tipo = args.get("tipo", "entrega")
        missao_id = args.get("missao_id") or self._missao_selecionada

        try:
            if tipo == "entrega":
                if not missao_id:
                    return ResultadoFerramenta(sucesso=False, erro="ID da missão obrigatório")
                relatorio = self._missoes.relatorio(missao_id)
                if relatorio is None:
                    return ResultadoFerramenta(sucesso=False, erro="Relatório não disponível")
                return ResultadoFerramenta(sucesso=True, dados={"relatorio": relatorio})

            if tipo == "placar":
                dias = args.get("dias", 30)
                placar = self._missoes.placar(dias)
                return ResultadoFerramenta(sucesso=True, dados={"placar": placar.__dict__})

            if tipo == "resumo_manha":
                desde_str = args.get("desde")
                desde = datetime.fromisoformat(desde_str) if desde_str else None
                resumo = self._missoes.resumo(desde)
                return ResultadoFerramenta(sucesso=True, dados={"resumo": resumo.__dict__})

            return ResultadoFerramenta(sucesso=False, erro=f"Tipo de relatório desconhecido: {tipo}")

        except NotFoundError as e:
            return ResultadoFerramenta(sucesso=False, erro=f"Não encontrado: {e}")
        except Exception as e:
            return ResultadoFerramenta(sucesso=False, erro=f"Erro ao gerar relatório: {e}")

    async def _explicar_falha(self, args: dict[str, Any]) -> ResultadoFerramenta:
        """Analisa causa raiz de erro/pausa/estouro."""
        agente = args.get("agente") or self._agente_selecionado
        missao_id = args.get("missao_id") or self._missao_selecionada

        if not agente and not missao_id:
            return ResultadoFerramenta(sucesso=False, erro="Agente ou missão obrigatório")

        try:
            analise = []

            if missao_id:
                m = self._missoes.obter(missao_id)
                eventos = self._missoes.eventos(missao_id)
                analise.append(f"Missão #{missao_id}: {m.dados.titulo}")
                analise.append(f"Estado atual: {m.estado.value}")
                analise.append(f"Eventos recentes: {len(eventos)}")

                # Verifica orçamento
                if m.dados.orcamento:
                    orcamento = m.dados.orcamento
                    # Análise simplificada
                    analise.append(f"Orçamento: {orcamento.max_acoes} ações, {orcamento.max_minutos} min")

            if agente and self._agentes is not None:
                a = self._agentes.agente(agente)
                if a:
                    analise.append(f"Agente: {agente}")
                    analise.append(f"Estado: {a.estado.value}")
                    # Verifica decisões pendentes para este agente
                    pendentes = [d for d in self._agentes.pendentes() if d.agente == agente]
                    if pendentes:
                        analise.append(f"Decisão pendente: {pendentes[0].resumo}")

            # Verifica caixa-preta para eventos recentes
            eventos_cb = self._caixa_preta.listar(limite=20, agente=agente)
            if eventos_cb:
                analise.append(f"Caixa-preta: {len(eventos_cb)} eventos recentes")
                for e in eventos_cb[-5:]:
                    analise.append(f"  - {e.tipo}: {e.texto[:100]}")

            return ResultadoFerramenta(
                sucesso=True,
                dados={
                    "analise": "\n".join(analise),
                    "agente": agente,
                    "missao_id": missao_id,
                },
            )

        except NotFoundError as e:
            return ResultadoFerramenta(sucesso=False, erro=f"Não encontrado: {e}")
        except Exception as e:
            return ResultadoFerramenta(sucesso=False, erro=f"Erro na análise: {e}")


class NemotronService:
    """Serviço principal do Nemotron: orquestra solicitações e execução de ferramentas.

    Alguns serviços são opcionais (None) para agentes especializados que não precisam deles:
    - Planner: não precisa de oficina, agentes, controle
    - Reviewer: não precisa de oficina, agentes, controle
    - Executor: precisa de todos
    """

    def __init__(
        self,
        cliente: NemotronClient,
        missoes: MissoesService,
        busca: BuscaService,
        caixa_preta: CaixaPretaService,
        auditoria: AuditLog,
        clock: Clock,
        barramento: Barramento,
        aprovacao_store: AprovacaoFerramentaStore,
        oficina: OficinaService | None = None,
        agentes: AgentesService | None = None,
        controle: ControleService | None = None,
        max_iteracoes: int = 3,
        continuacao_explicita: bool = True,
    ) -> None:
        self._cliente = cliente
        self._oficina = oficina
        self._missoes = missoes
        self._agentes = agentes
        self._controle = controle
        self._busca = busca
        self._caixa_preta = caixa_preta
        self._auditoria = auditoria
        self._clock = clock
        self._barramento = barramento
        self._aprovacao_store = aprovacao_store
        self._max_iteracoes = max_iteracoes
        self._continuacao_explicita = continuacao_explicita

    @property
    def disponivel(self) -> bool:
        return self._cliente.disponivel

    def _montar_contexto(self, agente: str | None, missao: int | None, principal: str) -> ContextoNemotron:
        """Monta o contexto autorizado para o Nemotron."""
        decisoes_pendentes = len(self._agentes.pendentes()) if self._agentes else 0
        missoes_ativas = len(
            [m for m in self._missoes.listar() if m.estado.value in ("planejando", "executando", "em_revisao")]
        )

        # Busca alertas críticos do monitoramento
        alertas_criticos = 0  # TODO: integrar com monitoring

        # Arquivos recentes da caixa-preta
        eventos = self._caixa_preta.listar(limite=10)
        arquivos_recentes: list[str] = []
        for e in eventos:
            if e.tipo in ("edit", "write", "read") and e.texto:
                # Extrai caminho do arquivo do texto
                pass

        # Janela de execução
        janela = self._oficina.janela if self._oficina else None
        modo_foco = (
            self._agentes.preferencias.foco_ligado()
            if self._agentes and hasattr(self._agentes, "preferencias")
            else False
        )

        return ContextoNemotron(
            agente_selecionado=agente,
            missao_selecionada=missao,
            arquivos_recentes=tuple(arquivos_recentes),
            decisoes_pendentes=decisoes_pendentes,
            missoes_ativas=missoes_ativas,
            alertas_criticos=alertas_criticos,
            janela_execucao=janela,
            modo_foco=modo_foco,
        )

    def processar(
        self,
        mensagem: str,
        principal: str,
        agente: str | None = None,
        missao: int | None = None,
        historico: list[str] | None = None,
        ferramentas: tuple[TipoFerramentaNemotron, ...] | None = None,
    ) -> RespostaNemotron:
        """Processa uma mensagem do usuário através do Nemotron."""
        if not self._cliente.disponivel:
            raise NemotronUnavailableError("Nemotron não disponível")

        contexto = self._montar_contexto(agente, missao, principal)

        solicitacao = SolicitacaoNemotron(
            mensagem=mensagem,
            contexto=contexto,
            historico_recente=tuple(historico or []),
            ferramentas_disponiveis=ferramentas
            or (
                TipoFerramentaNemotron.LER_CONTEXTO,
                TipoFerramentaNemotron.CONSULTAR_ESTADO,
                TipoFerramentaNemotron.PROPOR_PLANO,
                TipoFerramentaNemotron.COORDENAR_AGENTES,
                TipoFerramentaNemotron.GERAR_RELATORIO,
                TipoFerramentaNemotron.EXPLICAR_FALHA,
            ),
        )

        return self._cliente.processar(solicitacao)

    async def processar_com_ferramentas(
        self,
        mensagem: str,
        principal: str,
        agente: str | None = None,
        missao: int | None = None,
        historico: list[str] | None = None,
        ferramentas: tuple[TipoFerramentaNemotron, ...] | None = None,
        max_iteracoes: int | None = None,
        estado_anterior: dict[str, Any] | None = None,
    ) -> RespostaNemotron:
        """Processa mensagem e executa ferramentas em loop até conclusão.

        Args:
            mensagem: Mensagem do usuário (ou vazia para continuação)
            principal: Quem faz a requisição
            agente: Agente selecionado (opcional)
            missao: Missão selecionada (opcional)
            historico: Histórico de conversa anterior
            ferramentas: Ferramentas disponíveis (opcional)
            max_iteracoes: Override do limite (None = usa config do serviço)
            estado_anterior: Estado salvo para continuação explícita (chave 'historico_atual', 'iteracoes_usadas')
        """
        if not self._cliente.disponivel:
            raise NemotronUnavailableError("Nemotron não disponível")

        executor = NemotronExecutor(
            agente_selecionado=agente,
            missao_selecionada=missao,
            oficina=self._oficina,
            missoes=self._missoes,
            agentes=self._agentes,
            controle=self._controle,
            busca=self._busca,
            caixa_preta=self._caixa_preta,
            auditoria=self._auditoria,
            clock=self._clock,
            barramento=self._barramento,
            principal=principal,
            aprovacao_store=self._aprovacao_store,
        )

        contexto = self._montar_contexto(agente, missao, principal)
        historico_atual = list(historico or [])
        iteracoes_usadas = 0

        # Continuação explícita: restaura estado anterior
        if estado_anterior and self._continuacao_explicita:
            historico_atual = list(estado_anterior.get("historico_atual", []))
            iteracoes_usadas = int(estado_anterior.get("iteracoes_usadas", 0))
            # Se há mensagem nova, adiciona ao histórico
            if mensagem and mensagem != "CONTINUAR":
                historico_atual.append(f"Usuário: {mensagem}")

        max_iter = max_iteracoes if max_iteracoes is not None else self._max_iteracoes
        if max_iter <= 0:
            max_iter = 999  # ilimitado (com cuidado)

        for _ in range(max_iter - iteracoes_usadas):
            solicitacao = SolicitacaoNemotron(
                mensagem=mensagem if not historico_atual and not estado_anterior else "",
                contexto=contexto,
                historico_recente=tuple(historico_atual[-6:]),
                ferramentas_disponiveis=ferramentas
                or (
                    TipoFerramentaNemotron.LER_CONTEXTO,
                    TipoFerramentaNemotron.CONSULTAR_ESTADO,
                    TipoFerramentaNemotron.PROPOR_PLANO,
                    TipoFerramentaNemotron.COORDENAR_AGENTES,
                    TipoFerramentaNemotron.GERAR_RELATORIO,
                    TipoFerramentaNemotron.EXPLICAR_FALHA,
                ),
            )

            resposta = await self._cliente.processar_async(solicitacao)
            if mensagem and not estado_anterior:
                historico_atual.append(f"Usuário: {mensagem}")
                mensagem = ""  # só na primeira iteração
            historico_atual.append(f"Nemotron: {resposta.texto}")
            iteracoes_usadas += 1

            # Se não há chamadas de ferramenta nem plano, terminou
            if not resposta.chamadas_ferramenta and resposta.plano_proposto is None:
                return resposta

            # Executa as ferramentas solicitadas
            for chamada in resposta.chamadas_ferramenta:
                if chamada.requer_aprovacao:
                    # Ferramenta precisa de aprovação — retorna para o usuário aprovar
                    return RespostaNemotron(
                        texto=resposta.texto + f"\n\n⚠️ Ação requer aprovação: {chamada.descricao}",
                        chamadas_ferramenta=resposta.chamadas_ferramenta,
                        plano_proposto=resposta.plano_proposto,
                        requer_aprovacao_humana=True,
                        metadados={
                            **(resposta.metadados or {}),
                            "estado_continuacao": {
                                "historico_atual": historico_atual,
                                "iteracoes_usadas": iteracoes_usadas,
                            },
                        },
                    )

                resultado = await executor.executar(chamada)
                if resultado.sucesso:
                    historico_atual.append(f"Ferramenta {chamada.ferramenta.value}: OK")
                    if resultado.dados:
                        historico_atual.append(f"Resultado: {resultado.dados}")
                else:
                    historico_atual.append(f"Ferramenta {chamada.ferramenta.value}: ERRO - {resultado.erro}")
                    resposta = RespostaNemotron(
                        texto=resposta.texto + f"\n\n❌ Erro ao executar {chamada.ferramenta.value}: {resultado.erro}",
                        chamadas_ferramenta=resposta.chamadas_ferramenta,
                        plano_proposto=resposta.plano_proposto,
                        requer_aprovacao_humana=resposta.requer_aprovacao_humana,
                        metadados=resposta.metadados,
                    )

            # Se há plano proposto, retorna para aprovação
            if resposta.plano_proposto:
                return RespostaNemotron(
                    texto=resposta.texto,
                    chamadas_ferramenta=resposta.chamadas_ferramenta,
                    plano_proposto=resposta.plano_proposto,
                    requer_aprovacao_humana=True,
                    metadados={
                        **(resposta.metadados or {}),
                        "estado_continuacao": {
                            "historico_atual": historico_atual,
                            "iteracoes_usadas": iteracoes_usadas,
                        },
                    },
                )

            # Continua o loop para a próxima iteração
            mensagem = "Continue com a próxima ação baseada nos resultados acima."

        # Max iterações atingido - retorna com estado para continuação explícita
        return RespostaNemotron(
            texto=resposta.texto + "\n\n⚠️ Limite de iterações atingido. Envie 'CONTINUAR' para prosseguir.",
            chamadas_ferramenta=resposta.chamadas_ferramenta,
            plano_proposto=resposta.plano_proposto,
            requer_aprovacao_humana=resposta.requer_aprovacao_humana,
            metadados={
                **(resposta.metadados or {}),
                "iteracoes_esgotadas": True,
                "estado_continuacao": {
                    "historico_atual": historico_atual,
                    "iteracoes_usadas": iteracoes_usadas,
                },
            },
        )

    async def processar_stream_com_ferramentas(
        self,
        mensagem: str,
        principal: str,
        agente: str | None = None,
        missao: int | None = None,
        historico: list[str] | None = None,
        ferramentas: tuple[TipoFerramentaNemotron, ...] | None = None,
        max_iteracoes: int | None = None,
    ) -> AsyncIterator[RespostaNemotron]:
        """Processa mensagem com streaming real, executando ferramentas entre chunks.

        Yields RespostaNemotron parciais (stream_delta=True) e final.
        """
        if not self._cliente.disponivel:
            raise NemotronUnavailableError("Nemotron não disponível")

        executor = NemotronExecutor(
            agente_selecionado=agente,
            missao_selecionada=missao,
            oficina=self._oficina,
            missoes=self._missoes,
            agentes=self._agentes,
            controle=self._controle,
            busca=self._busca,
            caixa_preta=self._caixa_preta,
            auditoria=self._auditoria,
            clock=self._clock,
            barramento=self._barramento,
            principal=principal,
            aprovacao_store=self._aprovacao_store,
        )

        contexto = self._montar_contexto(agente, missao, principal)
        historico_atual = list(historico or [])
        max_iter = max_iteracoes if max_iteracoes is not None else self._max_iteracoes
        if max_iter <= 0:
            max_iter = 999

        for _ in range(max_iter):
            solicitacao = SolicitacaoNemotron(
                mensagem=mensagem if not historico_atual else "",
                contexto=contexto,
                historico_recente=tuple(historico_atual[-6:]),
                ferramentas_disponiveis=ferramentas
                or (
                    TipoFerramentaNemotron.LER_CONTEXTO,
                    TipoFerramentaNemotron.CONSULTAR_ESTADO,
                    TipoFerramentaNemotron.PROPOR_PLANO,
                    TipoFerramentaNemotron.COORDENAR_AGENTES,
                    TipoFerramentaNemotron.GERAR_RELATORIO,
                    TipoFerramentaNemotron.EXPLICAR_FALHA,
                ),
            )

            # Streaming da resposta do modelo
            texto_acumulado = ""
            resposta_final: RespostaNemotron | None = None
            stream_iter = self._cliente.processar_stream_async(solicitacao)
            async for chunk in stream_iter:  # type: ignore[attr-defined]
                if chunk.metadados and chunk.metadados.get("stream_delta"):
                    texto_acumulado += chunk.texto
                    yield RespostaNemotron(
                        texto=chunk.texto,
                        metadados={"stream_delta": True, "acumulado": texto_acumulado},
                    )
                else:
                    resposta_final = chunk
                    break

            if resposta_final is None:
                # Tenta processar o texto acumulado como resposta completa
                resposta_final = self._cliente.processar_resposta_texto(texto_acumulado, solicitacao)
                if resposta_final is None:
                    # Fallback: cria resposta mínima
                    resposta_final = RespostaNemotron(texto=texto_acumulado)

            # resposta_final é garantido não ser None aqui
            resposta = resposta_final

            if mensagem and not historico_atual:
                historico_atual.append(f"Usuário: {mensagem}")
                mensagem = ""
            historico_atual.append(f"Nemotron: {resposta.texto}")

            # Se não há chamadas de ferramenta nem plano, terminou
            if not resposta.chamadas_ferramenta and resposta.plano_proposto is None:
                yield resposta
                return

            # Executa as ferramentas solicitadas
            for chamada in resposta.chamadas_ferramenta:
                if chamada.requer_aprovacao:
                    yield RespostaNemotron(
                        texto=resposta.texto + f"\n\n⚠️ Ação requer aprovação: {chamada.descricao}",
                        chamadas_ferramenta=resposta.chamadas_ferramenta,
                        plano_proposto=resposta.plano_proposto,
                        requer_aprovacao_humana=True,
                        metadados=resposta.metadados,
                    )
                    return

                resultado = await executor.executar(chamada)
                if resultado.sucesso:
                    historico_atual.append(f"Ferramenta {chamada.ferramenta.value}: OK")
                    if resultado.dados:
                        historico_atual.append(f"Resultado: {resultado.dados}")
                else:
                    historico_atual.append(f"Ferramenta {chamada.ferramenta.value}: ERRO - {resultado.erro}")
                    erro_texto = f"\n\n❌ Erro ao executar {chamada.ferramenta.value}: {resultado.erro}"
                    yield RespostaNemotron(
                        texto=resposta.texto + erro_texto,
                        chamadas_ferramenta=resposta.chamadas_ferramenta,
                        plano_proposto=resposta.plano_proposto,
                        requer_aprovacao_humana=resposta.requer_aprovacao_humana,
                        metadados=resposta.metadados,
                    )
                    return

            # Se há plano proposto, retorna para aprovação
            if resposta.plano_proposto:
                yield RespostaNemotron(
                    texto=resposta.texto,
                    chamadas_ferramenta=resposta.chamadas_ferramenta,
                    plano_proposto=resposta.plano_proposto,
                    requer_aprovacao_humana=True,
                    metadados=resposta.metadados,
                )
                return

            # Continua o loop para a próxima iteração
            mensagem = "Continue com a próxima ação baseada nos resultados acima."

        # Max iterações atingido
        yield RespostaNemotron(
            texto=resposta.texto + "\n\n⚠️ Limite de iterações atingido.",
            chamadas_ferramenta=resposta.chamadas_ferramenta,
            plano_proposto=resposta.plano_proposto,
            requer_aprovacao_humana=resposta.requer_aprovacao_humana,
            metadados=resposta.metadados,
        )
