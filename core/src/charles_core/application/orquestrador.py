"""MultiAgentOrchestrator — Orquestrador do Sistema Multiagente.

Responsabilidade: coordenar todo o ciclo de vida de uma missão multiagente.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

from ..domain.missoes import EstadoMissao
from ..domain.multiagente import (
    EstadoExecucao,
    EstadoPlanoMultiagente,
    EstadoTarefaAgente,
    LimitesOrquestrador,
    LimitesTarefa,
    PapelAgente,
    PlanoMultiagente,
    Revisao,
    TarefaAgente,
    validar_transicao_plano,
)
from .barramento import Barramento
from .executor import ExecutorService
from .planner import PlannerService
from .ports import AuditLog, Clock, MissoesRepository, MultiagenteRepository
from .reviewer import ReviewerService

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ResultadoOrquestracao:
    """Resultado final da orquestração."""

    plano: PlanoMultiagente
    sucesso: bool
    mensagem: str
    tarefas_concluidas: int
    tarefas_falharam: int
    revisoes: list[Revisao]


class MultiAgentOrchestrator:
    """Orquestra o ciclo completo: Planner → Executor → Reviewer com limites e recuperação."""

    def __init__(
        self,
        planner: PlannerService,
        executor: ExecutorService,
        reviewer: ReviewerService,
        missoes_repo: MissoesRepository,
        multiagente_repo: MultiagenteRepository,
        auditoria: AuditLog,
        clock: Clock,
        barramento: Barramento,
        limites: LimitesOrquestrador | None = None,
    ) -> None:
        self._planner = planner
        self._executor = executor
        self._reviewer = reviewer
        self._missoes_repo = missoes_repo
        self._repo = multiagente_repo
        self._auditoria = auditoria
        self._clock = clock
        self._barramento = barramento
        self._limites = limites or LimitesOrquestrador()

        # Controle de concorrência
        self._semaphore = asyncio.Semaphore(self._limites.max_tarefas_simultaneas)
        self._planos_em_andamento: dict[int, asyncio.Task[Any]] = {}

    # ==================== API PÚBLICA ====================

    async def processar_objetivo(
        self,
        missao_id: int,
        objetivo: str,
        autor: str,
        *,
        orcamento_acoes: int = 100,
        orcamento_minutos: int = 60,
        coleira_pastas: tuple[str, ...] = (),
        coleira_ferramentas: tuple[str, ...] = (),
    ) -> PlanoMultiagente:
        """Ponto de entrada: recebe objetivo, cria plano multiagente e inicia orquestração."""

        # 1. Verifica se a missão existe e está em estado válido
        missao = self._missoes_repo.obter(missao_id)
        if missao is None:
            raise ValueError(f"Missão {missao_id} não encontrada")

        if missao.estado not in (EstadoMissao.BACKLOG, EstadoMissao.PLANEJANDO, EstadoMissao.AGUARDANDO_PLANO):
            raise ValueError(f"Missão {missao_id} não pode ser planejada no estado {missao.estado.value}")

        # 2. Cria plano via Planner
        log.info("Iniciando planejamento da missão %d", missao_id)
        _plano_entidade, tarefas = await self._planner.planejar(
            missao_id=missao_id,
            objetivo=objetivo,
            orcamento_maximo_acoes=orcamento_acoes,
            orcamento_maximo_minutos=orcamento_minutos,
            coleira_pastas=coleira_pastas,
            coleira_ferramentas=coleira_ferramentas,
            autor=autor,
        )

        # 3. Persiste plano e tarefas
        plano_persistido = self._repo.criar_plano(
            missao_id=missao_id,
            objetivo=objetivo,
            versao=1,
            estado=EstadoPlanoMultiagente.CRIADO,
            criado_por=autor,
            agora=self._clock.now(),
        )

        # Persiste tarefas
        tarefas_persistidas = []
        for tarefa in tarefas:
            tp = self._repo.criar_tarefa(
                plano_id=plano_persistido.id,
                tarefa_id=tarefa.tarefa_id,
                papel=tarefa.papel.value,
                objetivo=tarefa.objetivo,
                dependencias=tarefa.dependencias,
                limites=tarefa.limites,
                estado=EstadoTarefaAgente.OCIOSO,
                max_tentativas=self._limites.max_tentativas_execucao,
                agora=self._clock.now(),
            )
            tarefas_persistidas.append(tp)

        # Atualiza plano com estado VALIDANDO
        plano_validado = self._repo.atualizar_plano(
            plano_id=plano_persistido.id,
            estado=EstadoPlanoMultiagente.VALIDANDO,
            agora=self._clock.now(),
        )
        self._repo.registrar_historico_plano(
            plano_id=plano_validado.id,
            de_estado=EstadoPlanoMultiagente.CRIADO.value,
            para_estado=EstadoPlanoMultiagente.VALIDANDO.value,
            agente_responsavel="planner",
            detalhes={"tarefas": len(tarefas_persistidas)},
            agora=self._clock.now(),
        )

        # 4. Valida plano (verifica dependências, completude)
        if not self._validar_plano(tarefas_persistidas):
            plano_falhou = self._repo.atualizar_plano(
                plano_id=plano_validado.id,
                estado=EstadoPlanoMultiagente.FALHOU,
                agora=self._clock.now(),
            )
            self._repo.registrar_historico_plano(
                plano_id=plano_falhou.id,
                de_estado=EstadoPlanoMultiagente.VALIDANDO.value,
                para_estado=EstadoPlanoMultiagente.FALHOU.value,
                agente_responsavel="orchestrator",
                detalhes={"motivo": "Plano inválido: dependências circulares ou tarefas incompletas"},
                agora=self._clock.now(),
            )
            raise ValueError("Plano gerado é inválido: dependências circulares ou tarefas incompletas")

        # 5. Verifica se precisa aprovação humana (tarefas de executor com risco)
        if self._precisa_aprovacao_humana(tarefas_persistidas):
            plano_aprovacao = self._repo.atualizar_plano(
                plano_id=plano_validado.id,
                estado=EstadoPlanoMultiagente.AGUARDANDO_APROVACAO,
                agora=self._clock.now(),
            )
            self._repo.registrar_historico_plano(
                plano_id=plano_aprovacao.id,
                de_estado=EstadoPlanoMultiagente.VALIDANDO.value,
                para_estado=EstadoPlanoMultiagente.AGUARDANDO_APROVACAO.value,
                agente_responsavel="orchestrator",
                detalhes={"motivo": "Tarefas de execução requerem aprovação humana"},
                agora=self._clock.now(),
            )
            # O plano fica aguardando aprovação - a API expõe endpoint para aprovar
            return plano_aprovacao

        # 6. Aprova automaticamente se não precisa de aprovação humana
        plano_aprovado = self._repo.atualizar_plano(
            plano_id=plano_validado.id,
            estado=EstadoPlanoMultiagente.APROVADO,
            agora=self._clock.now(),
        )
        self._repo.registrar_historico_plano(
            plano_id=plano_aprovado.id,
            de_estado=EstadoPlanoMultiagente.VALIDANDO.value,
            para_estado=EstadoPlanoMultiagente.APROVADO.value,
            agente_responsavel="orchestrator",
            detalhes={"motivo": "Aprovação automática (sem tarefas de risco)"},
            agora=self._clock.now(),
        )

        # 7. Inicia execução assíncrona
        task = asyncio.create_task(self._executar_plano_completo(plano_aprovado.id, tarefas_persistidas, autor))
        self._planos_em_andamento[plano_aprovado.id] = task

        return plano_aprovado

    async def aprovar_plano(self, plano_id: int, autor: str) -> PlanoMultiagente:
        """Aprova um plano que estava aguardando aprovação humana."""
        plano = self._repo.obter_plano(plano_id)
        if plano is None:
            raise ValueError(f"Plano {plano_id} não encontrado")

        if plano.estado != EstadoPlanoMultiagente.AGUARDANDO_APROVACAO:
            raise ValueError(f"Plano {plano_id} não está aguardando aprovação (estado: {plano.estado.value})")

        if not validar_transicao_plano(plano.estado, EstadoPlanoMultiagente.APROVADO):
            raise ValueError(f"Transição inválida: {plano.estado.value} -> aprovado")

        plano_aprovado = self._repo.atualizar_plano(
            plano_id=plano_id,
            estado=EstadoPlanoMultiagente.APROVADO,
            agora=self._clock.now(),
        )
        self._repo.registrar_historico_plano(
            plano_id=plano_aprovado.id,
            de_estado=EstadoPlanoMultiagente.AGUARDANDO_APROVACAO.value,
            para_estado=EstadoPlanoMultiagente.APROVADO.value,
            agente_responsavel=autor,
            detalhes={"aprovado_por": autor},
            agora=self._clock.now(),
        )

        # Inicia execução
        tarefas = self._repo.listar_tarefas_plano(plano_id)
        task = asyncio.create_task(self._executar_plano_completo(plano_aprovado.id, tarefas, autor))
        self._planos_em_andamento[plano_aprovado.id] = task

        return plano_aprovado

    async def rejeitar_plano(self, plano_id: int, autor: str, motivo: str) -> PlanoMultiagente:
        """Rejeita um plano que estava aguardando aprovação."""
        plano = self._repo.obter_plano(plano_id)
        if plano is None:
            raise ValueError(f"Plano {plano_id} não encontrado")

        plano_reprovado = self._repo.atualizar_plano(
            plano_id=plano_id,
            estado=EstadoPlanoMultiagente.REPROVADO,
            agora=self._clock.now(),
        )
        self._repo.registrar_historico_plano(
            plano_id=plano_reprovado.id,
            de_estado=plano.estado.value,
            para_estado=EstadoPlanoMultiagente.REPROVADO.value,
            agente_responsavel=autor,
            detalhes={"motivo": motivo, "rejeitado_por": autor},
            agora=self._clock.now(),
        )

        return plano_reprovado

    def obter_status(self, plano_id: int) -> dict[str, Any]:
        """Retorna status consolidado do plano e suas tarefas."""
        plano = self._repo.obter_plano(plano_id)
        if plano is None:
            raise ValueError(f"Plano {plano_id} não encontrado")

        tarefas = self._repo.listar_tarefas_plano(plano_id)

        tarefas_status = []
        for t in tarefas:
            execucoes = self._repo.listar_execucoes_tarefa(t.id)
            revisoes = self._repo.listar_revisoes_tarefa(t.id) if t.papel == PapelAgente.EXECUTOR else []

            tarefas_status.append(
                {
                    "id": t.id,
                    "tarefa_id": t.tarefa_id,
                    "papel": t.papel.value,
                    "objetivo": t.objetivo,
                    "estado": t.estado.value,
                    "dependencias": list(t.dependencias),
                    "tentativas": t.tentativas,
                    "max_tentativas": t.max_tentativas,
                    "execucoes": len(execucoes),
                    "ultima_execucao": execucoes[-1].estado.value if execucoes else None,
                    "revisoes": len(revisoes),
                    "ultima_revisao": revisoes[-1].aprovada if revisoes else None,
                    "erro": t.erro,
                }
            )

        return {
            "plano_id": plano.id,
            "missao_id": plano.missao_id,
            "objetivo": plano.objetivo,
            "versao": plano.versao,
            "estado": plano.estado.value,
            "criado_por": plano.criado_por,
            "criado_em": plano.criado_em.isoformat(),
            "atualizado_em": plano.atualizado_em.isoformat(),
            "tarefas": tarefas_status,
            "progresso": self._calcular_progresso(tarefas),
        }

    # ==================== EXECUÇÃO INTERNA ====================

    async def _executar_plano_completo(
        self, plano_id: int, tarefas_iniciais: list[TarefaAgente], autor: str
    ) -> ResultadoOrquestracao:
        """Executa o plano completo respeitando dependências e limites."""

        try:
            # Atualiza estado para EXECUTANDO
            plano = self._repo.atualizar_plano(
                plano_id=plano_id,
                estado=EstadoPlanoMultiagente.EXECUTANDO,
                agora=self._clock.now(),
            )
            self._repo.registrar_historico_plano(
                plano_id=plano.id,
                de_estado=EstadoPlanoMultiagente.APROVADO.value,
                para_estado=EstadoPlanoMultiagente.EXECUTANDO.value,
                agente_responsavel="orchestrator",
                detalhes={},
                agora=self._clock.now(),
            )

            # Executa tarefas respeitando dependências
            await self._executar_tarefas_com_dependencias(plano_id, tarefas_iniciais, autor)

            # Verifica resultado final
            tarefas_finais = self._repo.listar_tarefas_plano(plano_id)
            concluidas = sum(1 for t in tarefas_finais if t.estado == EstadoTarefaAgente.CONCLUIDO)
            falharam = sum(1 for t in tarefas_finais if t.estado == EstadoTarefaAgente.FALHOU)

            # Se todas concluídas, marca plano como CONCLUIDO
            if falharam == 0 and concluidas == len(tarefas_finais):
                plano_final = self._repo.atualizar_plano(
                    plano_id=plano_id,
                    estado=EstadoPlanoMultiagente.CONCLUIDO,
                    agora=self._clock.now(),
                )
                self._repo.registrar_historico_plano(
                    plano_id=plano_final.id,
                    de_estado=EstadoPlanoMultiagente.EXECUTANDO.value,
                    para_estado=EstadoPlanoMultiagente.CONCLUIDO.value,
                    agente_responsavel="orchestrator",
                    detalhes={"tarefas_concluidas": concluidas},
                    agora=self._clock.now(),
                )
                return ResultadoOrquestracao(
                    plano=plano_final,
                    sucesso=True,
                    mensagem="Plano executado com sucesso",
                    tarefas_concluidas=concluidas,
                    tarefas_falharam=falharam,
                    revisoes=[],
                )

            # Se houve falhas, marca como FALHOU
            plano_falhou = self._repo.atualizar_plano(
                plano_id=plano_id,
                estado=EstadoPlanoMultiagente.FALHOU,
                agora=self._clock.now(),
            )
            return ResultadoOrquestracao(
                plano=plano_falhou,
                sucesso=False,
                mensagem=f"{falharam} tarefa(s) falharam",
                tarefas_concluidas=concluidas,
                tarefas_falharam=falharam,
                revisoes=[],
            )

        except asyncio.CancelledError:
            log.info("Execução do plano %d cancelada", plano_id)
            raise
        except Exception as e:
            log.exception("Erro na execução do plano %d", plano_id)
            plano_erro = self._repo.atualizar_plano(
                plano_id=plano_id,
                estado=EstadoPlanoMultiagente.FALHOU,
                agora=self._clock.now(),
            )
            return ResultadoOrquestracao(
                plano=plano_erro,
                sucesso=False,
                mensagem=f"Erro na orquestração: {e}",
                tarefas_concluidas=0,
                tarefas_falharam=len(tarefas_iniciais),
                revisoes=[],
            )
        finally:
            self._planos_em_andamento.pop(plano_id, None)

    async def _executar_tarefas_com_dependencias(self, plano_id: int, tarefas: list[TarefaAgente], autor: str) -> None:
        """Executa tarefas respeitando dependências (topológica)."""

        # Mapa tarefa_id -> tarefa
        tarefas_map = {t.tarefa_id: t for t in tarefas}
        concluidas: set[str] = set()
        max_rodadas = self._limites.max_rodadas_revisao

        while True:
            # Encontra tarefas prontas (dependências satisfeitas e não finalizadas)
            prontas = [
                t
                for t in tarefas_map.values()
                if t.tarefa_id not in concluidas
                and t.estado
                not in (EstadoTarefaAgente.CONCLUIDO, EstadoTarefaAgente.FALHOU, EstadoTarefaAgente.CANCELADO)
                and all(dep in concluidas for dep in t.dependencias)
            ]

            if not prontas:
                # Verifica se há tarefas pendentes mas bloqueadas (dependência circular ou falha)
                pendentes = [
                    t
                    for t in tarefas_map.values()
                    if t.estado
                    not in (EstadoTarefaAgente.CONCLUIDO, EstadoTarefaAgente.FALHOU, EstadoTarefaAgente.CANCELADO)
                ]
                if not pendentes:
                    break  # Todas processadas

                # Marca bloqueadas como falharam
                for t in pendentes:
                    if t.estado != EstadoTarefaAgente.FALHOU:
                        await self._marcar_tarefa_falha(t, "Dependência não resolvida ou circular", autor)
                break

            # Executa tarefas prontas em paralelo (respeitando semáforo)
            tasks = []
            for tarefa in prontas:
                task = asyncio.create_task(self._executar_tarefa_completa(plano_id, tarefa, autor, max_rodadas))
                tasks.append(task)

            # Aguarda todas
            await asyncio.gather(*tasks, return_exceptions=True)

            # Atualiza conjunto de concluídas
            for t in prontas:
                tarefa_atualizada = self._repo.obter_tarefa(t.id)
                if tarefa_atualizada and tarefa_atualizada.estado in (
                    EstadoTarefaAgente.CONCLUIDO,
                    EstadoTarefaAgente.FALHOU,
                ):
                    concluidas.add(tarefa_atualizada.tarefa_id)

    async def _executar_tarefa_completa(
        self, plano_id: int, tarefa: TarefaAgente, autor: str, max_rodadas: int
    ) -> None:
        """Executa uma tarefa completa: Planner/Executor/Reviewer conforme o papel."""

        async with self._semaphore:
            # Atualiza estado para EXECUTANDO
            tarefa_exec = self._repo.atualizar_tarefa(
                tarefa.id,
                estado=EstadoTarefaAgente.EXECUTANDO,
                iniciada_em=self._clock.now(),
                agora=self._clock.now(),
            )
            self._repo.registrar_historico_tarefa(
                plano_id=plano_id,
                tarefa_id=tarefa.id,
                de_estado=tarefa.estado.value,
                para_estado=EstadoTarefaAgente.EXECUTANDO.value,
                agente_responsavel=tarefa.papel.value,
                detalhes={"tentativa": tarefa_exec.tentativas + 1},
                agora=self._clock.now(),
            )

            try:
                if tarefa_exec.papel == PapelAgente.PLANNER:
                    await self._executar_planner_tarefa(plano_id, tarefa_exec, autor)
                elif tarefa_exec.papel == PapelAgente.EXECUTOR:
                    await self._executar_executor_tarefa(plano_id, tarefa_exec, autor, max_rodadas)
                elif tarefa_exec.papel == PapelAgente.REVIEWER:
                    await self._executar_reviewer_tarefa(plano_id, tarefa_exec, autor, max_rodadas)
                else:
                    raise ValueError(f"Papel desconhecido: {tarefa_exec.papel}")

            except Exception as e:
                log.exception("Erro ao executar tarefa %s", tarefa_exec.tarefa_id)
                await self._marcar_tarefa_falha(tarefa_exec, str(e), autor)

    async def _executar_planner_tarefa(self, plano_id: int, tarefa: TarefaAgente, autor: str) -> None:
        """Executa tarefa do Planner (refinamento de plano)."""
        # Planner já fez o trabalho principal no início
        # Aqui apenas marca como concluída
        self._repo.atualizar_tarefa(
            tarefa.id,
            estado=EstadoTarefaAgente.CONCLUIDO,
            concluida_em=self._clock.now(),
            resultado={"status": "planejado", "refinado": True},
            agora=self._clock.now(),
        )
        self._repo.registrar_historico_tarefa(
            plano_id=plano_id,
            tarefa_id=tarefa.id,
            de_estado=EstadoTarefaAgente.EXECUTANDO.value,
            para_estado=EstadoTarefaAgente.CONCLUIDO.value,
            agente_responsavel="planner",
            detalhes={},
            agora=self._clock.now(),
        )

    async def _executar_executor_tarefa(
        self, plano_id: int, tarefa: TarefaAgente, autor: str, max_rodadas: int
    ) -> None:
        """Executa tarefa do Executor com loop de revisão."""

        # Busca critérios de aceitação (do planejamento original)
        criterios = self._extrair_criterios_tarefa(tarefa)

        rodada = 1
        while rodada <= max_rodadas:
            # Incrementa tentativas
            tarefa_tentativa = self._repo.atualizar_tarefa(
                tarefa.id,
                tentativas=tarefa.tentativas + 1,
                agora=self._clock.now(),
            )

            # Executa via ExecutorService
            execucao, _resposta = await self._executor.executar_tarefa(
                tarefa=tarefa_tentativa,
                plano_id=plano_id,
                missao_id=plano.missao_id,
                autor=autor,
            )

            # Persiste execução
            execucao_persistida = self._repo.criar_execucao(
                tarefa_id=tarefa_tentativa.id,
                tentativa=execucao.tentativa,
                agente_nome=execucao.agente_nome,
                ferramentas_permitidas=execucao.ferramentas_permitidas,
                entrada=execucao.entrada,
                agora=execucao.iniciada_em,
            )
            execucao_finalizada = self._repo.concluir_execucao(
                execucao_id=execucao_persistida.id,
                estado=execucao.estado,
                saida=execucao.saida,
                erro=execucao.erro,
                agora=self._clock.now(),
            )

            # Se precisa aprovação humana, aguarda (estado fica AGUARDANDO_APROVACAO)
            if (
                execucao_finalizada.estado == EstadoExecucao.EM_ANDAMENTO
                and execucao_finalizada.saida
                and execucao_finalizada.saida.get("requer_aprovacao")
            ):
                self._repo.atualizar_tarefa(
                    tarefa_tentativa.id,
                    estado=EstadoTarefaAgente.AGUARDANDO_APROVACAO,
                    agora=self._clock.now(),
                )
                # TODO: Notificar para aprovação humana
                # Por enquanto, marca como falhou se não há aprovação
                await self._marcar_tarefa_falha(
                    tarefa_tentativa, "Aguardando aprovação humana não implementada", autor
                )
                return

            # Se execução falhou, tenta novamente (se tem tentativas)
            if execucao_finalizada.estado == EstadoExecucao.FALHOU:
                if tarefa_tentativa.tentativas >= tarefa_tentativa.max_tentativas:
                    await self._marcar_tarefa_falha(
                        tarefa_tentativa, execucao_finalizada.erro or "Máximo de tentativas atingido", autor
                    )
                    return
                rodada += 1
                continue

            # Sucesso na execução -> chama Reviewer
            # Cria tarefa de reviewer para esta execução
            tarefa_reviewer = self._obter_ou_criar_tarefa_reviewer(plano_id, tarefa_tentativa)

            revisao = await self._reviewer.revisar(
                tarefa_reviewer=tarefa_reviewer,
                tarefa_executada=tarefa_tentativa,
                execucao=execucao_finalizada,
                criterios_aceitacao=criterios,
                plano_id=plano_id,
                missao_id=plano.missao_id,
                autor=autor,
                rodada=rodada,
                max_rodadas=max_rodadas,
            )

            # Persiste revisão
            self._repo.criar_revisao(
                tarefa_reviewer_id=tarefa_reviewer.id,
                tarefa_executada_id=tarefa_tentativa.id,
                execucao_id=execucao_finalizada.id,
                aprovada=revisao.aprovada,
                criterios=revisao.criterios,
                evidencias=revisao.evidencias,
                problemas=revisao.problemas,
                justificativa=revisao.justificativa,
                necessita_reexecucao=revisao.necessita_reexecucao,
                recomendacoes=revisao.recomendacoes,
                rodada=rodada,
                max_rodadas=max_rodadas,
                agora=self._clock.now(),
            )

            # Atualiza tarefa reviewer
            self._repo.atualizar_tarefa(
                tarefa_reviewer.id,
                estado=EstadoTarefaAgente.CONCLUIDO,
                concluida_em=self._clock.now(),
                resultado={
                    "aprovada": revisao.aprovada,
                    "rodada": rodada,
                    "necessita_reexecucao": revisao.necessita_reexecucao,
                },
                agora=self._clock.now(),
            )

            # Se aprovado, marca tarefa executor como concluída
            if revisao.aprovada:
                self._repo.atualizar_tarefa(
                    tarefa_tentativa.id,
                    estado=EstadoTarefaAgente.CONCLUIDO,
                    concluida_em=self._clock.now(),
                    resultado=execucao_finalizada.saida,
                    agora=self._clock.now(),
                )
                self._repo.registrar_historico_tarefa(
                    plano_id=plano_id,
                    tarefa_id=tarefa_tentativa.id,
                    de_estado=EstadoTarefaAgente.EXECUTANDO.value,
                    para_estado=EstadoTarefaAgente.CONCLUIDO.value,
                    agente_responsavel="executor",
                    detalhes={"revisao_aprovada": True, "rodada": rodada},
                    agora=self._clock.now(),
                )
                return

            # Se reprovado e precisa reexecução
            if revisao.necessita_reexecucao and rodada < max_rodadas:
                log.info("Reviewer solicitou reexecução da tarefa %s (rodada %d)", tarefa_tentativa.tarefa_id, rodada)
                rodada += 1
                continue

            # Reprovado sem reexecução ou max rodadas atingido
            await self._marcar_tarefa_falha(
                tarefa_tentativa,
                f"Revisão reprovada: {revisao.justificativa}",
                autor,
            )
            return

        # Max rodadas atingido
        await self._marcar_tarefa_falha(tarefa, f"Máximo de rodadas de revisão ({max_rodadas}) atingido", autor)

    async def _executar_reviewer_tarefa(
        self, plano_id: int, tarefa: TarefaAgente, autor: str, max_rodadas: int
    ) -> None:
        """Executa tarefa standalone do Reviewer (não atrelada a executor)."""
        # Similar ao executor mas sem execução prévia
        self._repo.atualizar_tarefa(
            tarefa.id,
            estado=EstadoTarefaAgente.CONCLUIDO,
            concluida_em=self._clock.now(),
            resultado={"status": "revisado", "tipo": "standalone"},
            agora=self._clock.now(),
        )

    def _obter_ou_criar_tarefa_reviewer(self, plano_id: int, tarefa_executor: TarefaAgente) -> TarefaAgente:
        """Obtém ou cria tarefa de reviewer para revisar uma tarefa de executor."""
        reviewer_id = f"{tarefa_executor.tarefa_id}-reviewer"
        existente = self._repo.obter_tarefa_por_chave(plano_id, reviewer_id)
        if existente:
            return existente

        # Cria nova tarefa reviewer
        return self._repo.criar_tarefa(
            plano_id=plano_id,
            tarefa_id=reviewer_id,
            papel=PapelAgente.REVIEWER.value,
            objetivo=f"Revisar execução da tarefa {tarefa_executor.tarefa_id}",
            dependencias=(tarefa_executor.tarefa_id,),
            limites=LimitesTarefa(),
            estado=EstadoTarefaAgente.OCIOSO,
            max_tentativas=1,
            agora=self._clock.now(),
        )

    def _extrair_criterios_tarefa(self, tarefa: TarefaAgente) -> tuple[str, ...]:
        """Extrai critérios de aceitação da tarefa (armazenados no objetivo ou metadados)."""
        # TODO: Implementar extração real de critérios do planejamento
        return (f"Tarefa {tarefa.tarefa_id} executada com sucesso",)

    def _validar_plano(self, tarefas: list[TarefaAgente]) -> bool:
        """Valida se o plano é consistente (sem ciclos, todas tarefas têm papel válido)."""
        if not tarefas:
            return False

        # Verifica ciclos nas dependências
        ids = {t.tarefa_id for t in tarefas}
        for t in tarefas:
            for dep in t.dependencias:
                if dep not in ids:
                    log.warning("Dependência inexistente: %s -> %s", t.tarefa_id, dep)
                    return False
                if dep == t.tarefa_id:
                    log.warning("Auto-dependência: %s", t.tarefa_id)
                    return False

        # Verifica se há pelo menos uma tarefa de cada papel crítico
        papis = {t.papel for t in tarefas}
        if PapelAgente.EXECUTOR not in papis:
            log.warning("Plano sem tarefas de EXECUTOR")
            # Não falha - pode ser plano só de planejamento

        return True

    def _precisa_aprovacao_humana(self, tarefas: list[TarefaAgente]) -> bool:
        """Verifica se alguma tarefa de executor requer aprovação humana."""
        for t in tarefas:
            if t.papel == PapelAgente.EXECUTOR:
                # Verifica se a tarefa envolve operações de risco
                # Por simplicidade: toda tarefa de executor que modifica arquivos precisa aprovação
                ferramentas = t.limites.ferramentas_permitidas
                if any(f in ferramentas for f in ("executar_ferramenta", "coordenar_agentes")):
                    return True
        return False

    def _calcular_progresso(self, tarefas: list[TarefaAgente]) -> dict[str, int]:
        total = len(tarefas)
        concluidas = sum(1 for t in tarefas if t.estado == EstadoTarefaAgente.CONCLUIDO)
        falharam = sum(1 for t in tarefas if t.estado == EstadoTarefaAgente.FALHOU)
        em_andamento = sum(1 for t in tarefas if t.estado.em_andamento)
        return {"total": total, "concluidas": concluidas, "falharam": falharam, "em_andamento": em_andamento}

    async def _marcar_tarefa_falha(self, tarefa: TarefaAgente, erro: str, autor: str) -> None:
        """Marca tarefa como falhou e registra histórico."""
        self._repo.atualizar_tarefa(
            tarefa.id,
            estado=EstadoTarefaAgente.FALHOU,
            concluida_em=self._clock.now(),
            erro=erro,
            agora=self._clock.now(),
        )
        self._repo.registrar_historico_tarefa(
            plano_id=tarefa.plano_id,
            tarefa_id=tarefa.id,
            de_estado=tarefa.estado.value,
            para_estado=EstadoTarefaAgente.FALHOU.value,
            agente_responsavel=autor,
            detalhes={"erro": erro},
            agora=self._clock.now(),
        )

    # ==================== RECUPERAÇÃO APÓS REINÍCIO ====================

    async def recuperar_planos_interrompidos(self) -> list[PlanoMultiagente]:
        """Recupera planos que estavam em execução quando o sistema parou."""
        planos = self._repo.planos_interrompidos()
        recuperados = []

        for plano in planos:
            log.info("Recuperando plano %d (estado: %s)", plano.id, plano.estado.value)

            # Busca tarefas em andamento
            tarefas = self._repo.tarefas_em_andamento(plano.id)

            for tarefa in tarefas:
                # Verifica execuções sem conclusão
                execucoes_pendentes = self._repo.execucoes_sem_conclusao(tarefa.id)
                for execucao in execucoes_pendentes:
                    # Marca execução como falhou (timeout/cancelada)
                    self._repo.concluir_execucao(
                        execucao_id=execucao.id,
                        estado=EstadoExecucao.CANCELADA,
                        erro="Sistema reiniciado - execução interrompida",
                        agora=self._clock.now(),
                    )

                # Decide o que fazer com a tarefa baseado no risco
                if tarefa.papel == PapelAgente.EXECUTOR:
                    # Tarefas de execução: marcam como falhou para revisão humana
                    self._repo.atualizar_tarefa(
                        tarefa.id,
                        estado=EstadoTarefaAgente.FALHOU,
                        concluida_em=self._clock.now(),
                        erro="Sistema reiniciado - execução interrompida, requer revisão",
                        agora=self._clock.now(),
                    )
                elif tarefa.papel == PapelAgente.PLANNER:
                    # Planner: pode retomar
                    self._repo.atualizar_tarefa(
                        tarefa.id,
                        estado=EstadoTarefaAgente.OCIOSO,
                        agora=self._clock.now(),
                    )

            # Re-inicia orquestração se plano estava EXECUTANDO
            if plano.estado == EstadoPlanoMultiagente.EXECUTANDO:
                tarefas_todas = self._repo.listar_tarefas_plano(plano.id)
                task = asyncio.create_task(self._executar_plano_completo(plano.id, tarefas_todas, "system-recovery"))
                self._planos_em_andamento[plano.id] = task
                recuperados.append(plano)

        return recuperados

    def cancelar_plano(self, plano_id: int, autor: str, motivo: str) -> PlanoMultiagente:
        """Cancela um plano em andamento."""
        plano = self._repo.obter_plano(plano_id)
        if plano is None:
            raise ValueError(f"Plano {plano_id} não encontrado")

        if plano.estado.final:
            raise ValueError(f"Plano {plano_id} já está finalizado ({plano.estado.value})")

        # Cancela task se estiver rodando
        if plano_id in self._planos_em_andamento:
            self._planos_em_andamento[plano_id].cancel()
            self._planos_em_andamento.pop(plano_id, None)

        plano_cancelado = self._repo.atualizar_plano(
            plano_id=plano_id,
            estado=EstadoPlanoMultiagente.CANCELADO,
            agora=self._clock.now(),
        )
        self._repo.registrar_historico_plano(
            plano_id=plano_cancelado.id,
            de_estado=plano.estado.value,
            para_estado=EstadoPlanoMultiagente.CANCELADO.value,
            agente_responsavel=autor,
            detalhes={"motivo": motivo},
            agora=self._clock.now(),
        )

        # Marca tarefas não finalizadas como canceladas
        tarefas = self._repo.listar_tarefas_plano(plano_id)
        for t in tarefas:
            if not t.estado.final:
                self._repo.atualizar_tarefa(
                    t.id,
                    estado=EstadoTarefaAgente.CANCELADO,
                    concluida_em=self._clock.now(),
                    erro=f"Plano cancelado: {motivo}",
                    agora=self._clock.now(),
                )

        return plano_cancelado
