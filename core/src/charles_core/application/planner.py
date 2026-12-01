"""PlannerService — Agente de Planejamento do Sistema Multiagente.

Responsabilidade: transformar objetivos em planos estruturados e executáveis.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from ..domain.multiagente import (
    FERRAMENTAS_PLANNER,
    EstadoPlanoMultiagente,
    EstadoTarefaAgente,
    LimitesTarefa,
    PapelAgente,
    PlanoMultiagente,
    TarefaAgente,
)
from ..domain.nemotron import (
    RespostaNemotron,
    TipoFerramentaNemotron,
)
from .barramento import Barramento
from .nemotron import NemotronService
from .ports import AprovacaoFerramentaStore, AuditLog, Clock, NemotronClient

log = logging.getLogger(__name__)


class PlannerService:
    """Serviço especializado do Planner: planeja, decomõe e estrutura objetivos."""

    def __init__(
        self,
        cliente: NemotronClient,
        missoes: Any,  # MissoesService
        caixa_preta: Any,  # CaixaPretaService
        busca: Any,  # BuscaService
        auditoria: AuditLog,
        clock: Clock,
        barramento: Barramento,
        aprovacao_store: AprovacaoFerramentaStore,
        max_iteracoes: int = 3,
        continuacao_explicita: bool = True,
    ) -> None:
        self._cliente = cliente
        self._missoes = missoes
        self._caixa_preta = caixa_preta
        self._busca = busca
        self._auditoria = auditoria
        self._clock = clock
        self._barramento = barramento
        self._aprovacao_store = aprovacao_store
        self._max_iteracoes = max_iteracoes
        self._continuacao_explicita = continuacao_explicita

        # NemotronService especializado apenas para ferramentas de planner
        self._service = NemotronService(
            cliente=cliente,
            oficina=None,  # Planner não precisa de oficina
            missoes=missoes,
            agentes=None,
            controle=None,
            busca=busca,
            caixa_preta=caixa_preta,
            auditoria=auditoria,
            clock=clock,
            barramento=barramento,
            aprovacao_store=aprovacao_store,
            max_iteracoes=max_iteracoes,
            continuacao_explicita=continuacao_explicita,
        )

    async def planejar(
        self,
        missao_id: int,
        objetivo: str,
        orcamento_maximo_acoes: int,
        orcamento_maximo_minutos: int,
        coleira_pastas: tuple[str, ...],
        coleira_ferramentas: tuple[str, ...],
        autor: str,
        historico: list[str] | None = None,
    ) -> tuple[PlanoMultiagente, list[TarefaAgente]]:
        """Planeja uma missão: decompor objetivo em tarefas para Planner/Executor/Reviewer."""

        # Busca contexto da missão
        missao = self._missoes.obter(missao_id)
        if missao is None:
            raise ValueError(f"Missão {missao_id} não encontrada")

        # Monta mensagem para o Planner
        mensagem = (
            f"Planeje a seguinte missão decompondo em tarefas para 3 agentes especializados:\n\n"
            f"Missão #{missao_id}: {missao.dados.titulo}\n"
            f"Objetivo: {objetivo}\n\n"
            f"Restrições:\n"
            f"- Orçamento total: {orcamento_maximo_acoes} ações, {orcamento_maximo_minutos} minutos\n"
            f"- Pastas permitidas: {list(coleira_pastas) if coleira_pastas else 'todas'}\n"
            f"- Ferramentas permitidas na coleira: {list(coleira_ferramentas) if coleira_ferramentas else 'todas'}\n\n"
            f"REGRAS DE PLANEJAMENTO:\n"
            f"1. Crie tarefas para PLANNER (refinamento), EXECUTOR (implementação), REVIEWER (validação)\n"
            f"2. Cada tarefa deve ter objetivo claro, dependências e critérios de aceitação\n"
            f"3. Tarefas de EXECUTOR que modificam código PRECISAM de aprovação humana\n"
            f"4. Tarefas de REVIEWER devem validar evidências contra critérios\n"
            f"5. Retorne APENAS JSON válido\n\n"
            f"ESTRUTURA ESPERADA:\n"
            f'{{\n  "tarefas": [\n'
            f"    {{\n"
            f'      "papel": "planner|executor|reviewer",\n'
            f'      "objetivo": "descrição da tarefa",\n'
            f'      "dependencias": ["id_tarefa_anterior"],\n'
            f'      "limites": '
            f'{{"max_acoes": 20, "max_minutos": 15, "escopo_arquivos": [], '
            f'"ferramentas_permitidas": []}},\n'
            f'      "criterios_aceitacao": ["critério 1", "critério 2"]\n'
            f"    }}\n"
            f"  ]\n"
            f"}}"
        )

        # Converte ferramentas string para TipoFerramentaNemotron
        ferramentas_tipadas = tuple(TipoFerramentaNemotron(f) for f in FERRAMENTAS_PLANNER)

        # Chama o Nemotron com ferramentas restritas do Planner
        resposta = await self._service.processar_com_ferramentas(
            mensagem=mensagem,
            principal=autor,
            agente=f"planner-missao-{missao_id}",
            missao=missao_id,
            historico=historico or [],
            ferramentas=ferramentas_tipadas,
        )

        # Parse do plano proposto
        tarefas = self._parse_plano_resposta(resposta, missao_id)

        # Cria entidade de plano (será persistida pelo orquestrador)
        plano = PlanoMultiagente(
            id=0,  # Será preenchido na persistência
            missao_id=missao_id,
            objetivo=objetivo,
            versao=1,
            estado=EstadoPlanoMultiagente.CRIADO,
            criado_por=autor,
            criado_em=self._clock.now(),
            atualizado_em=self._clock.now(),
        )

        # Auditoria
        self._auditoria.record(
            "multiagente_plano_criado",
            self._clock.now(),
            None,
            f"Plano criado para missão #{missao_id}: {len(tarefas)} tarefas",
        )

        return plano, tarefas

    def _parse_plano_resposta(self, resposta: RespostaNemotron, missao_id: int) -> list[TarefaAgente]:
        """Parseia a resposta do Nemotron em tarefas estruturadas."""
        tarefas = []

        # Tenta extrair do plano_proposto primeiro
        if resposta.plano_proposto:
            passos = list(resposta.plano_proposto.passos)
            for i, passo in enumerate(passos):
                if isinstance(passo, str):
                    tarefa = TarefaAgente(
                        id=0,
                        plano_id=0,
                        tarefa_id=f"{missao_id}-planner-{i}",
                        papel=PapelAgente.EXECUTOR,  # Default
                        objetivo=passo,
                        dependencias=(),
                        limites=LimitesTarefa(),
                        estado=EstadoTarefaAgente.OCIOSO,
                        tentativas=0,
                        max_tentativas=3,
                        criado_em=self._clock.now(),
                        iniciada_em=None,
                        concluida_em=None,
                        resultado=None,
                        erro=None,
                    )
                    tarefas.append(tarefa)
            return tarefas

        # Tenta extrair JSON do texto
        try:
            dados = json.loads(resposta.texto)
            tarefas_json = dados.get("tarefas", [])
            for i, t in enumerate(tarefas_json):
                papel_str = t.get("papel", "executor")
                try:
                    papel = PapelAgente(papel_str)
                except ValueError:
                    papel = PapelAgente.EXECUTOR

                limites_dict = t.get("limites", {})
                limites = LimitesTarefa(
                    max_acoes=limites_dict.get("max_acoes", 20),
                    max_minutos=limites_dict.get("max_minutos", 15),
                    escopo_arquivos=tuple(limites_dict.get("escopo_arquivos", [])),
                    ferramentas_permitidas=tuple(limites_dict.get("ferramentas_permitidas", [])),
                )

                tarefa = TarefaAgente(
                    id=0,
                    plano_id=0,
                    tarefa_id=f"{missao_id}-{papel.value}-{i}",
                    papel=papel,
                    objetivo=t.get("objetivo", ""),
                    dependencias=tuple(t.get("dependencias", [])),
                    limites=limites,
                    estado=EstadoTarefaAgente.OCIOSO,
                    tentativas=0,
                    max_tentativas=3,
                    criado_em=self._clock.now(),
                    iniciada_em=None,
                    concluida_em=None,
                    resultado=None,
                    erro=None,
                )
                tarefas.append(tarefa)
        except json.JSONDecodeError:
            # Fallback: cria uma tarefa genérica
            tarefa = TarefaAgente(
                id=0,
                plano_id=0,
                tarefa_id=f"{missao_id}-executor-0",
                papel=PapelAgente.EXECUTOR,
                objetivo=resposta.texto[:500] if resposta.texto else "Executar plano",
                dependencias=(),
                limites=LimitesTarefa(),
                estado=EstadoTarefaAgente.OCIOSO,
                tentativas=0,
                max_tentativas=3,
                criado_em=self._clock.now(),
                iniciada_em=None,
                concluida_em=None,
                resultado=None,
                erro=None,
            )
            tarefas.append(tarefa)

        return tarefas

    async def refinar_plano(
        self,
        plano: PlanoMultiagente,
        tarefas_existentes: list[TarefaAgente],
        feedback: str,
        autor: str,
    ) -> list[TarefaAgente]:
        """Refina um plano existente baseado em feedback (replanejamento)."""
        # Monta contexto com tarefas atuais
        tarefas_texto = "\n".join(
            [
                f"- {t.tarefa_id} ({t.papel.value}): {t.objetivo} [{t.estado.value if t.estado else 'pendente'}]"
                for t in tarefas_existentes
            ]
        )

        mensagem = (
            f"Refine o plano da missão #{plano.missao_id} baseado no feedback:\n\n"
            f"Objetivo original: {plano.objetivo}\n"
            f"Tarefas atuais:\n{tarefas_texto}\n\n"
            f"Feedback: {feedback}\n\n"
            f"Retorne o plano COMPLETO e ATUALIZADO em JSON (mesma estrutura do planejamento inicial)."
        )

        ferramentas_tipadas = tuple(TipoFerramentaNemotron(f) for f in FERRAMENTAS_PLANNER)
        resposta = await self._service.processar_com_ferramentas(
            mensagem=mensagem,
            principal=autor,
            agente=f"planner-missao-{plano.missao_id}-refino",
            missao=plano.missao_id,
            historico=[],
            ferramentas=ferramentas_tipadas,
        )

        return self._parse_plano_resposta(resposta, plano.missao_id)
