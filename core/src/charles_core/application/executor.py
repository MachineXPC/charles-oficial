"""ExecutorService — Agente de Execução do Sistema Multiagente.

Responsabilidade: executar as etapas autorizadas de um plano.
"""

from __future__ import annotations

import logging
from typing import Any

from ..domain.multiagente import (
    FERRAMENTAS_EXECUTOR,
    EstadoExecucao,
    ExecucaoTarefa,
    PapelAgente,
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


class ExecutorService:
    """Serviço especializado do Executor: executa tarefas autorizadas."""

    def __init__(
        self,
        cliente: NemotronClient,
        oficina: Any,  # OficinaService
        missoes: Any,  # MissoesService
        agentes: Any,  # AgentesService
        controle: Any,  # ControleService
        busca: Any,  # BuscaService
        caixa_preta: Any,  # CaixaPretaService
        auditoria: AuditLog,
        clock: Clock,
        barramento: Barramento,
        aprovacao_store: AprovacaoFerramentaStore,
        max_iteracoes: int = 5,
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

        # NemotronService especializado para ferramentas de executor
        self._service = NemotronService(
            cliente=cliente,
            oficina=oficina,
            missoes=missoes,
            agentes=agentes,
            controle=controle,
            busca=busca,
            caixa_preta=caixa_preta,
            auditoria=auditoria,
            clock=clock,
            barramento=barramento,
            aprovacao_store=aprovacao_store,
            max_iteracoes=max_iteracoes,
            continuacao_explicita=continuacao_explicita,
        )

    async def executar_tarefa(
        self,
        tarefa: TarefaAgente,
        plano_id: int,
        missao_id: int,
        autor: str,
        ferramentas_permitidas: tuple[str, ...] | None = None,
        estado_anterior: dict[str, Any] | None = None,
    ) -> tuple[ExecucaoTarefa, RespostaNemotron]:
        """Executa uma tarefa do tipo EXECUTOR."""

        if tarefa.papel != PapelAgente.EXECUTOR:
            raise ValueError(f"ExecutorService só executa tarefas de EXECUTOR, recebeu {tarefa.papel}")

        # Verifica dependências
        if not self._dependencias_satisfeitas(tarefa, plano_id):
            raise RuntimeError(f"Dependências não satisfeitas para tarefa {tarefa.tarefa_id}")

        # Ferramentas permitidas para esta tarefa
        ferramentas = ferramentas_permitidas or tuple(tarefa.limites.ferramentas_permitidas) or FERRAMENTAS_EXECUTOR

        # Cria registro de execução
        execucao = ExecucaoTarefa(
            id=0,
            tarefa_id=tarefa.id,
            tentativa=tarefa.tentativas + 1,
            agente_nome=f"executor-{tarefa.tarefa_id}",
            ferramentas_permitidas=ferramentas,
            entrada={"objetivo": tarefa.objetivo, "plano_id": plano_id, "missao_id": missao_id},
            saida=None,
            estado=EstadoExecucao.EM_ANDAMENTO,
            erro=None,
            iniciada_em=self._clock.now(),
            concluida_em=None,
        )

        # Auditoria
        self._auditoria.record(
            "multiagente_execucao_iniciada",
            self._clock.now(),
            None,
            f"Execução iniciada: tarefa {tarefa.tarefa_id} (tentativa {execucao.tentativa})",
        )

        ferramentas_tipadas = tuple(TipoFerramentaNemotron(f) for f in ferramentas)

        try:
            # Executa via Nemotron
            resposta = await self._service.processar_com_ferramentas(
                mensagem=tarefa.objetivo,
                principal=autor,
                agente=f"executor-{tarefa.tarefa_id}",
                missao=missao_id,
                historico=[],
                ferramentas=ferramentas_tipadas,
                estado_anterior=estado_anterior,
            )

            # Verifica se precisa de aprovação humana
            if resposta.requer_aprovacao_humana:
                execucao_atualizada = ExecucaoTarefa(
                    id=execucao.id,
                    tarefa_id=execucao.tarefa_id,
                    tentativa=execucao.tentativa,
                    agente_nome=execucao.agente_nome,
                    ferramentas_permitidas=execucao.ferramentas_permitidas,
                    entrada=execucao.entrada,
                    saida={"requer_aprovacao": True, "texto": resposta.texto},
                    estado=EstadoExecucao.EM_ANDAMENTO,
                    erro=None,
                    iniciada_em=execucao.iniciada_em,
                    concluida_em=None,
                )
                return execucao_atualizada, resposta

            # Extrai resultado
            resultado = self._extrair_resultado(resposta)
            execucao_atualizada = ExecucaoTarefa(
                id=execucao.id,
                tarefa_id=execucao.tarefa_id,
                tentativa=execucao.tentativa,
                agente_nome=execucao.agente_nome,
                ferramentas_permitidas=execucao.ferramentas_permitidas,
                entrada=execucao.entrada,
                saida=resultado,
                estado=EstadoExecucao.CONCLUIDA,
                erro=None,
                iniciada_em=execucao.iniciada_em,
                concluida_em=self._clock.now(),
            )

            self._auditoria.record(
                "multiagente_execucao_concluida",
                self._clock.now(),
                None,
                f"Execução concluída: tarefa {tarefa.tarefa_id}",
            )

            return execucao_atualizada, resposta

        except Exception as e:
            log.exception("Erro ao executar tarefa %s", tarefa.tarefa_id)
            execucao_atualizada = ExecucaoTarefa(
                id=execucao.id,
                tarefa_id=execucao.tarefa_id,
                tentativa=execucao.tentativa,
                agente_nome=execucao.agente_nome,
                ferramentas_permitidas=execucao.ferramentas_permitidas,
                entrada=execucao.entrada,
                saida=None,
                estado=EstadoExecucao.FALHOU,
                erro=str(e),
                iniciada_em=execucao.iniciada_em,
                concluida_em=self._clock.now(),
            )

            self._auditoria.record(
                "multiagente_execucao_falhou",
                self._clock.now(),
                None,
                f"Execução falhou: tarefa {tarefa.tarefa_id} - {e}",
            )

            return execucao_atualizada, resposta

    def _dependencias_satisfeitas(self, tarefa: TarefaAgente, plano_id: int) -> bool:
        """Verifica se todas as dependências da tarefa foram concluídas."""
        # TODO: Implementar verificação real consultando o repositório
        # Por enquanto, assume satisfeito (o orquestrador já faz isso)
        return True

    def _extrair_resultado(self, resposta: RespostaNemotron) -> dict[str, Any]:
        """Extrai resultado estruturado da resposta do Nemotron."""
        resultado: dict[str, Any] = {
            "texto": resposta.texto,
            "chamadas_ferramenta": len(resposta.chamadas_ferramenta),
            "plano_proposto": resposta.plano_proposto is not None,
        }

        if resposta.chamadas_ferramenta:
            resultado["ferramentas_executadas"] = [
                {
                    "ferramenta": c.ferramenta.value,
                    "argumentos": c.argumentos,
                    "descricao": c.descricao,
                }
                for c in resposta.chamadas_ferramenta
            ]

        if resposta.plano_proposto:
            resultado["plano"] = {
                "passos": list(resposta.plano_proposto.passos),
                "estimativa_acoes": resposta.plano_proposto.estimativa_acoes,
                "estimativa_minutos": resposta.plano_proposto.estimativa_minutos,
                "riscos": list(resposta.plano_proposto.riscos_identificados),
            }

        return resultado

    async def continuar_execucao(
        self,
        execucao: ExecucaoTarefa,
        tarefa: TarefaAgente,
        plano_id: int,
        missao_id: int,
        autor: str,
        aprovacao_id: str | None = None,
    ) -> tuple[ExecucaoTarefa, RespostaNemotron]:
        """Continua execução após aprovação humana."""
        # TODO: Implementar continuação com estado_anterior
        return await self.executar_tarefa(tarefa, plano_id, missao_id, autor)
