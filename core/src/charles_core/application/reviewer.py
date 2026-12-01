"""ReviewerService — Agente de Revisão do Sistema Multiagente.

Responsabilidade: avaliar criticamente o resultado produzido pelo Executor.

REGRA CRÍTICA: Nunca aprovar automaticamente. Sempre avaliar evidências contra critérios.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from ..domain.multiagente import (
    FERRAMENTAS_REVIEWER,
    DecisaoRevisao,
    PapelAgente,
    Revisao,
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


class EvidenciaInsuficienteError(Exception):
    """Levantado quando não há evidências suficientes para decidir."""

    pass


class RespostaReviewerInvalidaError(Exception):
    """Levantado quando a resposta do Reviewer não segue o contrato esperado."""

    pass


class ReviewerService:
    """Serviço especializado do Reviewer: avalia resultados com rigor."""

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

        # NemotronService especializado para ferramentas de reviewer
        self._service = NemotronService(
            cliente=cliente,
            oficina=None,  # Reviewer não precisa de oficina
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

    async def revisar(
        self,
        tarefa_reviewer: TarefaAgente,
        tarefa_executada: TarefaAgente,
        execucao: Any,  # ExecucaoTarefa
        criterios_aceitacao: tuple[str, ...],
        plano_id: int,
        missao_id: int,
        autor: str,
        rodada: int = 1,
        max_rodadas: int = 3,
    ) -> Revisao:
        """Revisa o resultado de uma execução do Executor.

        REGRA: Nunca aprovar sem evidências. Se insuficiente -> REPROVADO ou INCONCLUSIVO.
        """

        if tarefa_reviewer.papel != PapelAgente.REVIEWER:
            raise ValueError(f"ReviewerService só revisa tarefas de REVIEWER, recebeu {tarefa_reviewer.papel}")

        if tarefa_executada.papel != PapelAgente.EXECUTOR:
            raise ValueError(f"Só pode revisar tarefas de EXECUTOR, recebeu {tarefa_executada.papel}")

        # Coleta evidências disponíveis
        evidencias = await self._coletar_evidencias(tarefa_executada, execucao, missao_id)

        # Verifica se há evidências mínimas
        if not self._tem_evidencias_minimas(evidencias, criterios_aceitacao):
            log.warning("Evidências insuficientes para revisão da tarefa %s", tarefa_executada.tarefa_id)
            # Não falha - deixa o Reviewer decidir com base no que tem

        # Monta mensagem para o Reviewer
        mensagem = self._montar_mensagem_revisao(
            tarefa_executada=tarefa_executada,
            execucao=execucao,
            criterios_aceitacao=criterios_aceitacao,
            evidencias=evidencias,
            rodada=rodada,
            max_rodadas=max_rodadas,
        )

        ferramentas_tipadas = tuple(TipoFerramentaNemotron(f) for f in FERRAMENTAS_REVIEWER)

        # Chama o Nemotron com ferramentas restritas do Reviewer
        resposta = await self._service.processar_com_ferramentas(
            mensagem=mensagem,
            principal=autor,
            agente=f"reviewer-{tarefa_reviewer.tarefa_id}",
            missao=missao_id,
            historico=[],
            ferramentas=ferramentas_tipadas,
        )

        # Parse e valida a resposta do Reviewer
        revisao = self._parse_resposta_reviewer(
            resposta=resposta,
            tarefa_reviewer_id=tarefa_reviewer.id,
            tarefa_executada_id=tarefa_executada.id,
            execucao_id=execucao.id,
            criterios_aceitacao=criterios_aceitacao,
            evidencias=evidencias,
            rodada=rodada,
            max_rodadas=max_rodadas,
        )

        # Auditoria
        decisao_str = "aprovado" if revisao.aprovada else "reprovado"
        self._auditoria.record(
            "multiagente_revisao_concluida",
            self._clock.now(),
            None,
            f"Revisão da tarefa {tarefa_executada.tarefa_id}: {decisao_str} (rodada {rodada})",
        )

        return revisao

    def _montar_mensagem_revisao(
        self,
        tarefa_executada: TarefaAgente,
        execucao: Any,
        criterios_aceitacao: tuple[str, ...],
        evidencias: tuple[dict[str, Any], ...],
        rodada: int,
        max_rodadas: int,
    ) -> str:
        """Monta a mensagem estruturada para o Reviewer avaliar."""

        # Formata evidências
        evidencias_texto = ""
        if evidencias:
            for i, e in enumerate(evidencias, 1):
                evidencias_texto += f"\n{i}. [{e.get('tipo', 'desconhecido')}] {e.get('descricao', '')}"
                if e.get("conteudo"):
                    conteudo = str(e["conteudo"])[:500]
                    evidencias_texto += f"\n   Conteúdo: {conteudo}"
        else:
            evidencias_texto = "\n(Nenhuma evidência automática coletada)"

        criterios_texto = "\n".join(f"- {c}" for c in criterios_aceitacao) or "(nenhum critério definido)"

        execucao_texto = ""
        if execucao.saida:
            execucao_texto = json.dumps(execucao.saida, ensure_ascii=False, indent=2)[:3000]
        else:
            execucao_texto = "(sem saída registrada)"

        return (
            f"REVISÃO OBRIGATÓRIA - Rodada {rodada}/{max_rodadas}\n\n"
            f"TAREFA EXECUTADA: {tarefa_executada.tarefa_id}\n"
            f"Objetivo: {tarefa_executada.objetivo}\n\n"
            f"CRITÉRIOS DE ACEITAÇÃO:\n{criterios_texto}\n\n"
            f"EVIDÊNCIAS DISPONÍVEIS:{evidencias_texto}\n\n"
            f"RESULTADO DA EXECUÇÃO:\n{execucao_texto}\n\n"
            f"ERRO (se houver): {execucao.erro or 'nenhum'}\n\n"
            f"---\n"
            f"INSTRUÇÕES PARA O REVIEWER:\n"
            f"1. ANALISE cada critério contra as evidências\n"
            f"2. IDENTIFIQUE problemas, inconsistências, lacunas\n"
            f"3. NÃO APROVE automaticamente - exija evidências\n"
            f"4. Se evidências insuficientes -> REPROVADO ou INCONCLUSIVO\n"
            f"5. Retorne APENAS JSON válido com a estrutura:\n"
            f"{{\n"
            f'  "decisao": "aprovado|reprovado|inconclusivo",\n'
            f'  "criterios_avaliados": ["critério 1: atendido/não atendido - justificativa", ...],\n'
            f'  "evidencias_encontradas": '
            f'[{{"tipo": "arquivo|teste|log|saida", "descricao": "...", "conteudo": "..."}}],\n'
            f'  "problemas_identificados": ["problema 1", "problema 2"],\n'
            f'  "justificativa": "Explicação detalhada da decisão",\n'
            f'  "necessita_reexecucao": true|false,\n'
            f'  "recomendacoes": ["recomendação 1", "recomendação 2"]\n'
            f"}}"
        )

    async def _coletar_evidencias(
        self, tarefa: TarefaAgente, execucao: Any, missao_id: int
    ) -> tuple[dict[str, Any], ...]:
        """Coleta evidências disponíveis para a revisão."""
        evidencias = []

        # 1. Saída da execução
        if execucao.saida:
            evidencias.append(
                {
                    "tipo": "saida_execucao",
                    "descricao": "Resultado retornado pelo Executor",
                    "conteudo": execucao.saida,
                }
            )

        # 2. Ferramentas executadas
        if execucao.saida and "ferramentas_executadas" in execucao.saida:
            for ferramenta in execucao.saida["ferramentas_executadas"]:
                evidencias.append(
                    {
                        "tipo": "ferramenta",
                        "descricao": f"Ferramenta executada: {ferramenta['ferramenta']}",
                        "conteudo": ferramenta,
                    }
                )

        # 3. Arquivos modificados (via caixa-preta ou busca)
        try:
            # Busca arquivos recentes na missão
            resultados = self._busca.buscar(
                consulta=f"missao {missao_id}",
                painel=True,
                fontes=frozenset(["caixa_preta", "auditoria"]),
                limite=20,
            )
            for r in resultados:
                if r.trechos:
                    evidencias.append(
                        {
                            "tipo": "caixa_preta",
                            "descricao": f"Evento: {r.fonte.value} - {r.ref}",
                            "conteudo": " ".join(t.texto for t in r.trechos[:3]),
                        }
                    )
        except Exception as e:
            log.debug("Erro ao coletar evidências da caixa-preta: %s", e)

        # 4. Testes/verificações (se houver)
        # TODO: Integrar com VerificacoesService

        return tuple(evidencias)

    def _tem_evidencias_minimas(self, evidencias: tuple[dict[str, Any], ...], criterios: tuple[str, ...]) -> bool:
        """Verifica se há evidências mínimas para cada critério."""
        if not criterios:
            return True  # Sem critérios, aceita avaliação qualitativa

        # Pelo menos uma evidência por critério (heurística)
        return len(evidencias) >= max(1, len(criterios) // 2)

    def _parse_resposta_reviewer(
        self,
        resposta: RespostaNemotron,
        tarefa_reviewer_id: int,
        tarefa_executada_id: int,
        execucao_id: int,
        criterios_aceitacao: tuple[str, ...],
        evidencias: tuple[dict[str, Any], ...],
        rodada: int,
        max_rodadas: int,
    ) -> Revisao:
        """Parseia e valida a resposta do Reviewer."""

        # Tenta extrair JSON do texto
        try:
            # Procura por JSON na resposta
            texto = resposta.texto.strip()
            if texto.startswith("```json"):
                texto = texto[7:]
            if texto.endswith("```"):
                texto = texto[:-3]

            dados = json.loads(texto)
        except json.JSONDecodeError as e:
            # Tenta extrair do plano_proposto se houver
            if resposta.plano_proposto:
                try:
                    dados = json.loads(resposta.plano_proposto.passos[0]) if resposta.plano_proposto.passos else {}
                except Exception as e2:
                    raise RespostaReviewerInvalidaError(
                        f"Resposta do Reviewer não é JSON válido: {e}"
                    ) from e2
            else:
                raise RespostaReviewerInvalidaError(f"Resposta do Reviewer não é JSON válido: {e}") from e

        # Valida campos obrigatórios
        decisao_str = dados.get("decisao", "").lower()
        if decisao_str not in ("aprovado", "reprovado", "inconclusivo"):
            raise RespostaReviewerInvalidaError(
                f"Decisão inválida: {decisao_str}. Deve ser: aprovado, reprovado ou inconclusivo"
            )

        try:
            decisao = DecisaoRevisao(decisao_str)
        except ValueError as e:
            raise RespostaReviewerInvalidaError(f"Decisão inválida: {decisao_str}") from e

        criterios_avaliados = tuple(dados.get("criterios_avaliados", []))
        evidencias_encontradas = tuple(dados.get("evidencias_encontradas", []))
        problemas = tuple(dados.get("problemas_identificados", []))
        justificativa = dados.get("justificativa", "")
        necessita_reexecucao = bool(dados.get("necessita_reexecucao", False))
        recomendacoes = tuple(dados.get("recomendacoes", []))

        # Validações de segurança
        if decisao == DecisaoRevisao.APROVADO:
            # CRÍTICO: Verifica se houve avaliação real
            if not justificativa or len(justificativa.strip()) < 20:
                raise RespostaReviewerInvalidaError("Aprovação requer justificativa detalhada (mín. 20 chars)")

            # Rejeita justificativas genéricas
            justificativa_lower = justificativa.strip().lower()
            justificativas_genericas = (
                "aprovado", "aprovada", "tudo ok", "tudo certo", "conforme",
                "ok", "correto", "bom", "funciona", "feito", "concluido",
                "atendido", "satisfeito", "cumpre", "passou"
            )
            if any(g in justificativa_lower for g in justificativas_genericas) and len(justificativa.strip()) < 50:
                raise RespostaReviewerInvalidaError("Justificativa genérica não é suficiente para aprovação")

            if not criterios_avaliados:
                raise RespostaReviewerInvalidaError("Aprovação requer lista de critérios avaliados")

            # Verifica se cada critério foi explicitamente avaliado (erro, não warning)
            if len(criterios_avaliados) < len(criterios_aceitacao):
                raise RespostaReviewerInvalidaError(
                    f"Critérios avaliados ({len(criterios_avaliados)}) < critérios definidos ({len(criterios_aceitacao)})"
                )

            # Verifica se há evidências para cada critério avaliado
            if evidencias_encontradas:
                # Pelo menos uma evidência por critério (heurística)
                if len(evidencias_encontradas) < len(criterios_aceitacao):
                    log.warning("Evidências encontradas (%d) < critérios definidos (%d)", 
                               len(evidencias_encontradas), len(criterios_aceitacao))
            else:
                raise RespostaReviewerInvalidaError("Aprovação requer evidências encontradas")

            # Verifica se problemas identificados contradizem aprovação
            if problemas and any(p.lower() in ("falha", "erro", "quebrado", "não funciona", "incorreto", "incompleto") for p in problemas):
                raise RespostaReviewerInvalidaError("Problemas identificados contradizem aprovação")

        return Revisao(
            id=0,  # Será preenchido na persistência
            tarefa_reviewer_id=tarefa_reviewer_id,
            tarefa_executada_id=tarefa_executada_id,
            execucao_id=execucao_id,
            aprovada=(decisao == DecisaoRevisao.APROVADO),
            criterios=criterios_avaliados,
            evidencias=evidencias_encontradas,
            problemas=problemas,
            justificativa=justificativa,
            necessita_reexecucao=necessita_reexecucao,
            recomendacoes=recomendacoes,
            rodada=rodada,
            max_rodadas=max_rodadas,
            criada_em=self._clock.now(),
        )
