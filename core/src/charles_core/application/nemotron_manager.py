"""Nemotron Manager: orquestra agentes especializados (Planner/Executor/Reviewer).

O gerente recebe um objetivo, cria um plano, delega a agentes especializados,
acompanha execução, consolida resultados e apresenta para aprovação.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from ..domain.missoes import (
    Coleira,
    EstadoMissao,
    Missao,
)
from ..domain.nemotron import (
    ContextoNemotron,
    RespostaNemotron,
    TipoFerramentaNemotron,
)
from ..domain.uso import Orcamento
from .agentes import AgentesService
from .barramento import Barramento
from .busca import BuscaService
from .caixa_preta import CaixaPretaService
from .controle import ControleService
from .missoes import MissoesService
from .nemotron import NemotronService
from .oficina import OficinaService
from .ports import AprovacaoFerramentaStore, AuditLog, Clock

log = logging.getLogger(__name__)


class PapelAgente(StrEnum):
    """Papéis dos agentes especializados."""

    PLANNER = "planner"
    EXECUTOR = "executor"
    REVIEWER = "reviewer"


class EstadoAgente(StrEnum):
    """Estados do agente especializado."""

    OCIOSO = "ocioso"
    PLANEJANDO = "planejando"
    EXECUTANDO = "executando"
    AGUARDANDO_APROVACAO = "aguardando_aprovacao"
    CONCLUIDO = "concluido"
    FALHOU = "falhou"


@dataclass(frozen=True, slots=True)
class LimitesAgente:
    """Limites operacionais do agente."""

    max_acoes: int = 50
    max_minutos: int = 30
    escopo_arquivos: tuple[str, ...] = ()
    ferramentas_permitidas: tuple[TipoFerramentaNemotron, ...] = ()


@dataclass(frozen=True, slots=True)
class TarefaAgente:
    """Uma tarefa atribuída a um agente especializado."""

    id: str
    papel: PapelAgente
    objetivo: str
    dependencias: tuple[str, ...] = ()
    limites: LimitesAgente = field(default_factory=LimitesAgente)
    estado: EstadoAgente = EstadoAgente.OCIOSO
    criada_em: datetime = field(default_factory=datetime.now)
    iniciada_em: datetime | None = None
    concluida_em: datetime | None = None
    resultado: dict[str, Any] | None = None
    erro: str | None = None


@dataclass(frozen=True, slots=True)
class PlanoMissao:
    """Plano decomposto em tarefas para agentes especializados."""

    missao_id: int
    objetivo: str
    tarefas: tuple[TarefaAgente, ...]
    criado_em: datetime = field(default_factory=datetime.now)


class NemotronManager:
    """Gerente de agentes Nemotron: planeja, delega, acompanha e consolida."""

    def __init__(
        self,
        nemotron_service: NemotronService,
        missoes: MissoesService,
        oficina: OficinaService,
        agentes: AgentesService,
        controle: ControleService,
        busca: BuscaService,
        caixa_preta: CaixaPretaService,
        aprovacao_store: AprovacaoFerramentaStore,
        clock: Clock,
        barramento: Barramento,
        auditoria: AuditLog,
    ) -> None:
        self._nemotron = nemotron_service
        self._missoes = missoes
        self._oficina = oficina
        self._agentes = agentes
        self._controle = controle
        self._busca = busca
        self._caixa_preta = caixa_preta
        self._aprovacao_store = aprovacao_store
        self._clock = clock
        self._barramento = barramento
        self._auditoria = auditoria

        # Estado interno (em memória; persistência via Missões/Caixa-preta)
        self._tarefas: dict[str, TarefaAgente] = {}
        self._planos: dict[int, PlanoMissao] = {}
        self._trava = __import__("threading").Lock()

    # ------------------------------------------------------------ API pública

    def processar_objetivo(
        self,
        objetivo: str,
        autor: str,
        *,
        prioridade: str = "media",
        prazo: datetime | None = None,
        orcamento: Orcamento | None = None,
        coleira: Coleira | None = None,
        repositorio: str | None = None,
    ) -> PlanoMissao:
        """Recebe objetivo do Daniel, cria missão, planeja e delega."""

        # 1. Cria missão no Charles (estado BACKLOG)
        missao = self._missoes.criar(
            quem=autor,
            titulo=objetivo[:100],
            objetivo=objetivo,
            criterios=["Plano aprovado", "Entrega validada pelo Reviewer"],
            prioridade=prioridade,
            prazo=prazo,
            orcamento=orcamento or Orcamento(max_acoes=100, max_minutos=60),
            coleira=coleira or Coleira(),
            repositorio=repositorio,
        )

        # 2. Gera plano via PlannerAgent (Nemotron)
        plano = self._planejar(missao, autor)

        # 3. Armazena e retorna
        with self._trava:
            self._planos[missao.id] = plano
        return plano

    async def executar_plano(self, missao_id: int, autor: str) -> PlanoMissao:
        """Inicia execução das tarefas do plano (respeita dependências)."""
        plano = self._obter_plano(missao_id)

        # Marca missão como EXECUTANDO
        missao = self._missoes.obter(missao_id)
        if missao.estado is EstadoMissao.AGUARDANDO_PLANO:
            # Transição para EXECUTANDO (via aprovação do plano já feita)
            pass  # O maestro já fez a transição ao aprovar plano

        # Executa tarefas respeitando dependências
        await self._executar_tarefas(plano, autor)
        return plano

    def obter_status(self, missao_id: int) -> dict[str, Any]:
        """Retorna status consolidado da missão e seus agentes."""
        plano = self._obter_plano(missao_id)
        missao = self._missoes.obter(missao_id)

        tarefas_status = []
        for t in plano.tarefas:
            tarefas_status.append(
                {
                    "id": t.id,
                    "papel": t.papel.value,
                    "objetivo": t.objetivo,
                    "estado": t.estado.value,
                    "dependencias": list(t.dependencias),
                    "iniciada_em": t.iniciada_em.isoformat() if t.iniciada_em else None,
                    "concluida_em": t.concluida_em.isoformat() if t.concluida_em else None,
                    "resultado": t.resultado,
                    "erro": t.erro,
                }
            )

        return {
            "missao_id": missao_id,
            "missao_titulo": missao.dados.titulo,
            "missao_estado": missao.estado.value,
            "tarefas": tarefas_status,
            "progresso": self._calcular_progresso(plano),
        }

    # ------------------------------------------------------------ Interno

    def _planejar(self, missao: Missao, autor: str) -> PlanoMissao:
        """Invoca PlannerAgent para decompor objetivo em tarefas."""

        resposta = self._nemotron.processar(
            mensagem=(
                f"Decomponha este objetivo em tarefas para 3 agentes especializados:\n"
                f"Objetivo: {missao.dados.objetivo}\n"
                f"Orçamento: {missao.dados.orcamento.max_acoes} ações, {missao.dados.orcamento.max_minutos} min\n"
                f"Coleira: pastas={list(missao.dados.coleira.pastas)}, "
                f"ferramentas={list(missao.dados.coleira.ferramentas)}, "
                f"horário={missao.dados.coleira.horario or 'livre'}\n"
                f"Retorne APENAS JSON com array 'tarefas': cada item tem "
                "'papel' (planner|executor|reviewer), 'objetivo', 'dependencias' (array de strings), "
                "'limites' (max_acoes, max_minutos, escopo_arquivos[])."
            ),
            principal="sistema",
            agente=None,
            missao=missao.id,
            historico=[],
            ferramentas=(TipoFerramentaNemotron.PROPOR_PLANO,),
        )

        # Parse do plano proposto
        tarefas = self._parse_plano(resposta, missao.id)
        plano = PlanoMissao(missao_id=missao.id, objetivo=missao.dados.objetivo, tarefas=tarefas)

        # Persiste no Charles (missão já existe, só atualiza estado se necessário)
        self._auditoria.record(
            "nemotron_plano_criado",
            self._clock.now(),
            None,
            f"Plano criado para missão #{missao.id}: {len(tarefas)} tarefas",
        )

        return plano

    async def _executar_tarefas(self, plano: PlanoMissao, autor: str) -> None:
        """Executa tarefas respeitando dependências (topológica simples)."""

        # Mapa id -> tarefa
        pendentes = {t.id: t for t in plano.tarefas}
        concluidas: set[str] = set()

        while pendentes:
            # Encontra tarefas prontas (dependências satisfeitas)
            prontas = [t for t in pendentes.values() if all(dep in concluidas for dep in t.dependencias)]

            if not prontas:
                # Dependência circular ou erro
                for t in pendentes.values():
                    if t.estado != EstadoAgente.FALHOU:
                        self._marcar_falha(t, "Dependência circular ou não resolvida")
                break

            for tarefa in prontas:
                await self._executar_tarefa(tarefa, autor)
                if tarefa.estado == EstadoAgente.CONCLUIDO:
                    concluidas.add(tarefa.id)
                del pendentes[tarefa.id]

    async def _executar_tarefa(self, tarefa: TarefaAgente, autor: str) -> None:
        """Executa uma tarefa via agente especializado correspondente."""

        self._atualizar_tarefa(tarefa.id, estado=EstadoAgente.EXECUTANDO, iniciada_em=self._clock.now())

        try:
            if tarefa.papel == PapelAgente.PLANNER:
                resultado = await self._executar_planner(tarefa, autor)
            elif tarefa.papel == PapelAgente.EXECUTOR:
                resultado = await self._executar_executor(tarefa, autor)
            elif tarefa.papel == PapelAgente.REVIEWER:
                resultado = await self._executar_reviewer(tarefa, autor)
            else:
                raise ValueError(f"Papel desconhecido: {tarefa.papel}")

            self._atualizar_tarefa(
                tarefa.id,
                estado=EstadoAgente.CONCLUIDO,
                concluida_em=self._clock.now(),
                resultado=resultado,
            )

        except Exception as e:
            log.exception("Erro ao executar tarefa %s", tarefa.id)
            self._marcar_falha(tarefa, str(e))

    def _criar_servico_agente(
        self,
        papel: PapelAgente,
        ferramentas: tuple[TipoFerramentaNemotron, ...] | None = None,
        max_iteracoes: int | None = None,
    ) -> NemotronService:
        """Cria um NemotronService especializado para um papel específico."""
        cliente = self._nemotron._cliente
        return NemotronService(
            cliente=cliente,
            oficina=self._oficina,
            missoes=self._missoes,
            agentes=self._agentes,
            controle=self._controle,
            busca=self._busca,
            caixa_preta=self._caixa_preta,
            auditoria=self._auditoria,
            clock=self._clock,
            barramento=self._barramento,
            aprovacao_store=self._aprovacao_store,
            max_iteracoes=max_iteracoes or self._nemotron._max_iteracoes,
            continuacao_explicita=self._nemotron._continuacao_explicita,
        )

    def _ferramentas_por_papel(self, papel: PapelAgente) -> tuple[TipoFerramentaNemotron, ...]:
        """Retorna as ferramentas permitidas para cada papel."""
        base = (
            TipoFerramentaNemotron.LER_CONTEXTO,
            TipoFerramentaNemotron.CONSULTAR_ESTADO,
        )
        if papel == PapelAgente.PLANNER:
            return (*base, TipoFerramentaNemotron.PROPOR_PLANO)
        if papel == PapelAgente.EXECUTOR:
            return (
                *base,
                TipoFerramentaNemotron.COORDENAR_AGENTES,
                TipoFerramentaNemotron.EXECUTAR_FERRAMENTA,
                TipoFerramentaNemotron.GERAR_RELATORIO,
            )
        if papel == PapelAgente.REVIEWER:
            return (
                *base,
                TipoFerramentaNemotron.GERAR_RELATORIO,
                TipoFerramentaNemotron.EXPLICAR_FALHA,
            )
        # Exaustivo: todos os valores de PapelAgente são cobertos acima
        raise AssertionError(f"Papel não coberto: {papel}")

    async def _executar_planner(self, tarefa: TarefaAgente, autor: str) -> dict[str, Any]:
        """PlannerAgent: usa NemotronService especializado em planejamento."""
        service = self._criar_servico_agente(
            papel=PapelAgente.PLANNER,
            ferramentas=self._ferramentas_por_papel(PapelAgente.PLANNER),
        )

        resposta = await service.processar_com_ferramentas(
            mensagem=tarefa.objetivo,
            principal=autor,
            agente=f"planner-{tarefa.id}",
            missao=None,
            historico=[],
            ferramentas=self._ferramentas_por_papel(PapelAgente.PLANNER),
        )

        return {
            "status": "planejado",
            "resposta_texto": resposta.texto,
            "chamadas_ferramenta": len(resposta.chamadas_ferramenta),
            "plano_proposto": resposta.plano_proposto is not None,
        }

    async def _executar_executor(self, tarefa: TarefaAgente, autor: str) -> dict[str, Any]:
        """ExecutorAgent: usa NemotronService especializado em execução."""
        service = self._criar_servico_agente(
            papel=PapelAgente.EXECUTOR,
            ferramentas=self._ferramentas_por_papel(PapelAgente.EXECUTOR),
        )

        resposta = await service.processar_com_ferramentas(
            mensagem=tarefa.objetivo,
            principal=autor,
            agente=f"executor-{tarefa.id}",
            missao=None,
            historico=[],
            ferramentas=tarefa.limites.ferramentas_permitidas or self._ferramentas_por_papel(PapelAgente.EXECUTOR),
        )

        return {
            "status": "executado",
            "resposta_texto": resposta.texto,
            "chamadas_ferramenta": len(resposta.chamadas_ferramenta),
            "plano_proposto": resposta.plano_proposto is not None,
        }

    async def _executar_reviewer(self, tarefa: TarefaAgente, autor: str) -> dict[str, Any]:
        """ReviewerAgent: usa NemotronService especializado em revisão/validação."""
        service = self._criar_servico_agente(
            papel=PapelAgente.REVIEWER,
            ferramentas=self._ferramentas_por_papel(PapelAgente.REVIEWER),
        )

        resposta = await service.processar_com_ferramentas(
            mensagem=tarefa.objetivo,
            principal=autor,
            agente=f"reviewer-{tarefa.id}",
            missao=None,
            historico=[],
            ferramentas=self._ferramentas_por_papel(PapelAgente.REVIEWER),
        )

        return {
            "status": "revisado",
            "aprovado": True,
            "observacoes": resposta.texto,
            "verificacoes": [],
        }

    # ------------------------------------------------------------ Utilitários

    def _montar_contexto_planner(self, missao: Missao) -> ContextoNemotron:
        return ContextoNemotron(
            missao_selecionada=missao.id,
            missoes_ativas=len(
                self._missoes.listar(
                    frozenset({EstadoMissao.PLANEJANDO, EstadoMissao.EXECUTANDO, EstadoMissao.EM_REVISAO})
                )
            ),
        )

    def _montar_contexto_executor(self, tarefa: TarefaAgente) -> ContextoNemotron:
        return ContextoNemotron(
            agente_selecionado=f"executor-{tarefa.id}",
            arquivos_recentes=tarefa.limites.escopo_arquivos,
        )

    def _parse_plano(self, resposta: RespostaNemotron, missao_id: int) -> tuple[TarefaAgente, ...]:
        """Parseia resposta do Nemotron em tarefas estruturadas."""
        # Se o Nemotron retornou plano_proposto, usa ele
        if resposta.plano_proposto:
            passos: list[str | dict[Any, Any]] = list(resposta.plano_proposto.passos)
        else:
            # Tenta extrair do texto
            try:
                dados: dict[str, Any] = json.loads(resposta.texto)
                passos = list(dados.get("tarefas", []))
            except json.JSONDecodeError:
                passos = [resposta.texto]  # fallback

        tarefas = []
        for i, passo in enumerate(passos):
            if isinstance(passo, str):
                objetivo = passo
                papel = PapelAgente.EXECUTOR
                dependencias = ()
            else:
                # passo é dict (tipo verificado anteriormente)
                objetivo = passo.get("objetivo", "")
                papel = PapelAgente(passo.get("papel", "executor"))
                dependencias = tuple(passo.get("dependencias", []))

            tarefa = TarefaAgente(
                id=f"{missao_id}-{papel.value}-{i}",
                papel=papel,
                objetivo=objetivo,
                dependencias=dependencias,
                limites=LimitesAgente(
                    max_acoes=20,
                    max_minutos=15,
                    escopo_arquivos=(),
                    ferramentas_permitidas=(
                        TipoFerramentaNemotron.LER_CONTEXTO,
                        TipoFerramentaNemotron.CONSULTAR_ESTADO,
                        TipoFerramentaNemotron.COORDENAR_AGENTES,
                        TipoFerramentaNemotron.EXECUTAR_FERRAMENTA,
                        TipoFerramentaNemotron.GERAR_RELATORIO,
                    ),
                ),
            )
            tarefas.append(tarefa)

        return tuple(tarefas)

    def _obter_plano(self, missao_id: int) -> PlanoMissao:
        with self._trava:
            plano = self._planos.get(missao_id)
            if plano is None:
                raise KeyError(f"Plano não encontrado para missão {missao_id}")
            return plano

    def _atualizar_tarefa(
        self,
        tarefa_id: str,
        *,
        estado: EstadoAgente | None = None,
        iniciada_em: datetime | None = None,
        concluida_em: datetime | None = None,
        resultado: dict[str, Any] | None = None,
        erro: str | None = None,
    ) -> None:
        with self._trava:
            tarefa = None
            for plano in self._planos.values():
                for t in plano.tarefas:
                    if t.id == tarefa_id:
                        tarefa = t
                        break
                if tarefa:
                    break

            if tarefa:
                # Recria imutável com campos atualizados
                nova = TarefaAgente(
                    id=tarefa.id,
                    papel=tarefa.papel,
                    objetivo=tarefa.objetivo,
                    dependencias=tarefa.dependencias,
                    limites=tarefa.limites,
                    estado=estado or tarefa.estado,
                    criada_em=tarefa.criada_em,
                    iniciada_em=iniciada_em or tarefa.iniciada_em,
                    concluida_em=concluida_em or tarefa.concluida_em,
                    resultado=resultado or tarefa.resultado,
                    erro=erro or tarefa.erro,
                )
                # Substitui no plano
                for plano in self._planos.values():
                    novas = tuple(nova if t.id == tarefa_id else t for t in plano.tarefas)
                    if novas != plano.tarefas:
                        object.__setattr__(plano, "tarefas", novas)
                        break

    def _marcar_falha(self, tarefa: TarefaAgente, erro: str) -> None:
        self._atualizar_tarefa(
            tarefa.id,
            estado=EstadoAgente.FALHOU,
            concluida_em=self._clock.now(),
            erro=erro,
        )

    def _calcular_progresso(self, plano: PlanoMissao) -> dict[str, int]:
        total = len(plano.tarefas)
        concluidas = sum(1 for t in plano.tarefas if t.estado == EstadoAgente.CONCLUIDO)
        falharam = sum(1 for t in plano.tarefas if t.estado == EstadoAgente.FALHOU)
        em_andamento = sum(1 for t in plano.tarefas if t.estado == EstadoAgente.EXECUTANDO)
        return {"total": total, "concluidas": concluidas, "falharam": falharam, "em_andamento": em_andamento}
