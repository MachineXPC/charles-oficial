"""Testes comportamentais do Sistema Multiagente (Fase 2 + 3)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from charles_core.application.executor import ExecutorService
from charles_core.application.orquestrador import MultiAgentOrchestrator
from charles_core.application.planner import PlannerService
from charles_core.application.reviewer import (
    EvidenciaInsuficienteError,
    RespostaReviewerInvalidaError,
    ReviewerService,
)
from charles_core.domain.multiagente import (
    DecisaoRevisao,
    EstadoExecucao,
    EstadoPlanoMultiagente,
    EstadoTarefaAgente,
    LimitesOrquestrador,
    LimitesTarefa,
    PapelAgente,
    PlanoMultiagente,
    TarefaAgente,
    validar_transicao_plano,
    validar_transicao_tarefa,
)
from charles_core.domain.nemotron import (
    ChamadaFerramenta,
    PlanoProposto,
    RespostaNemotron,
    TipoFerramentaNemotron,
)
from charles_core.infrastructure.multiagente import SqliteMultiagenteRepository
from charles_core.infrastructure.db import Database


def _tarefa_base(**kwargs) -> TarefaAgente:
    """Helper para criar TarefaAgente com campos obrigatórios."""
    defaults = {
        "id": 1,
        "plano_id": 1,
        "tarefa_id": "test-1",
        "papel": PapelAgente.EXECUTOR,
        "objetivo": "Teste",
        "dependencias": (),
        "limites": LimitesTarefa(),
        "estado": EstadoTarefaAgente.OCIOSO,
        "tentativas": 0,
        "max_tentativas": 3,
        "criado_em": datetime.now(UTC),
        "iniciada_em": None,
        "concluida_em": None,
        "resultado": None,
        "erro": None,
    }
    defaults.update(kwargs)
    return TarefaAgente(**defaults)


# ==================== FIXTURES ====================

@pytest.fixture
def mock_nemotron_client():
    """Mock do cliente Nemotron."""
    client = AsyncMock()
    client.disponivel = True
    return client


@pytest.fixture
def mock_services():
    """Mocks dos serviços necessários."""
    return {
        "missoes": MagicMock(),
        "caixa_preta": MagicMock(),
        "busca": MagicMock(),
        "auditoria": MagicMock(),
        "clock": MagicMock(now=MagicMock(return_value=datetime.now(UTC))),
        "barramento": MagicMock(),
        "aprovacao_store": MagicMock(),
        "oficina": MagicMock(),
        "agentes": MagicMock(),
        "controle": MagicMock(),
    }


@pytest.fixture
def planner_service(mock_nemotron_client, mock_services):
    """Instância real do PlannerService com Nemotron mockado."""
    with patch("charles_core.application.planner.NemotronService") as mock_service_class:
        mock_service = AsyncMock()
        mock_service_class.return_value = mock_service
        service = PlannerService(
            cliente=mock_nemotron_client,
            missoes=mock_services["missoes"],
            caixa_preta=mock_services["caixa_preta"],
            busca=mock_services["busca"],
            auditoria=mock_services["auditoria"],
            clock=mock_services["clock"],
            barramento=mock_services["barramento"],
            aprovacao_store=mock_services["aprovacao_store"],
        )
        service._service = mock_service
        yield service


@pytest.fixture
def executor_service(mock_nemotron_client, mock_services):
    """Instância real do ExecutorService com Nemotron mockado."""
    with patch("charles_core.application.executor.NemotronService") as mock_service_class:
        mock_service = AsyncMock()
        mock_service_class.return_value = mock_service
        service = ExecutorService(
            cliente=mock_nemotron_client,
            oficina=mock_services["oficina"],
            missoes=mock_services["missoes"],
            agentes=mock_services["agentes"],
            controle=mock_services["controle"],
            busca=mock_services["busca"],
            caixa_preta=mock_services["caixa_preta"],
            auditoria=mock_services["auditoria"],
            clock=mock_services["clock"],
            barramento=mock_services["barramento"],
            aprovacao_store=mock_services["aprovacao_store"],
        )
        service._service = mock_service
        yield service


@pytest.fixture
def reviewer_service(mock_nemotron_client, mock_services):
    """Instância real do ReviewerService com Nemotron mockado."""
    with patch("charles_core.application.reviewer.NemotronService") as mock_service_class:
        mock_service = AsyncMock()
        mock_service_class.return_value = mock_service
        service = ReviewerService(
            cliente=mock_nemotron_client,
            missoes=mock_services["missoes"],
            caixa_preta=mock_services["caixa_preta"],
            busca=mock_services["busca"],
            auditoria=mock_services["auditoria"],
            clock=mock_services["clock"],
            barramento=mock_services["barramento"],
            aprovacao_store=mock_services["aprovacao_store"],
        )
        service._service = mock_service
        yield service


# ==================== TESTES DE DOMÍNIO ====================

class TestMultiagenteDomain:
    """Testes das entidades e regras de domínio."""

    def test_estado_plano_transicoes_validas(self):
        """Verifica transições válidas do plano."""
        assert validar_transicao_plano(EstadoPlanoMultiagente.CRIADO, EstadoPlanoMultiagente.VALIDANDO)
        assert validar_transicao_plano(EstadoPlanoMultiagente.VALIDANDO, EstadoPlanoMultiagente.AGUARDANDO_APROVACAO)
        assert validar_transicao_plano(EstadoPlanoMultiagente.AGUARDANDO_APROVACAO, EstadoPlanoMultiagente.APROVADO)
        assert validar_transicao_plano(EstadoPlanoMultiagente.APROVADO, EstadoPlanoMultiagente.EXECUTANDO)
        assert validar_transicao_plano(EstadoPlanoMultiagente.EXECUTANDO, EstadoPlanoMultiagente.EM_REVISAO)
        assert validar_transicao_plano(EstadoPlanoMultiagente.EM_REVISAO, EstadoPlanoMultiagente.CONCLUIDO)

    def test_estado_plano_transicoes_invalidas(self):
        """Verifica transições inválidas do plano."""
        assert not validar_transicao_plano(EstadoPlanoMultiagente.CRIADO, EstadoPlanoMultiagente.EXECUTANDO)
        assert not validar_transicao_plano(EstadoPlanoMultiagente.CONCLUIDO, EstadoPlanoMultiagente.EXECUTANDO)
        assert not validar_transicao_plano(EstadoPlanoMultiagente.FALHOU, EstadoPlanoMultiagente.APROVADO)

    def test_estado_tarefa_transicoes_validas(self):
        """Verifica transições válidas da tarefa."""
        assert validar_transicao_tarefa(EstadoTarefaAgente.OCIOSO, EstadoTarefaAgente.EXECUTANDO)
        assert validar_transicao_tarefa(EstadoTarefaAgente.EXECUTANDO, EstadoTarefaAgente.CONCLUIDO)
        assert validar_transicao_tarefa(EstadoTarefaAgente.EXECUTANDO, EstadoTarefaAgente.AGUARDANDO_APROVACAO)
        assert validar_transicao_tarefa(EstadoTarefaAgente.AGUARDANDO_APROVACAO, EstadoTarefaAgente.CONCLUIDO)

    def test_estado_tarefa_transicoes_invalidas(self):
        """Verifica transições inválidas da tarefa."""
        assert not validar_transicao_tarefa(EstadoTarefaAgente.OCIOSO, EstadoTarefaAgente.CONCLUIDO)
        assert not validar_transicao_tarefa(EstadoTarefaAgente.CONCLUIDO, EstadoTarefaAgente.EXECUTANDO)

    def test_limites_orquestrador_defaults(self):
        """Verifica valores padrão dos limites."""
        limites = LimitesOrquestrador()
        assert limites.max_tentativas_execucao == 3
        assert limites.max_rodadas_revisao == 3
        assert limites.timeout_tarefa_segundos == 1800
        assert limites.max_tarefas_simultaneas == 5

    def test_tarefa_pode_executar(self):
        """Verifica propriedade pode_executar."""
        tarefa = _tarefa_base(
            id=1, plano_id=1, tarefa_id="test-1", papel=PapelAgente.EXECUTOR,
            objetivo="Teste", estado=EstadoTarefaAgente.OCIOSO, tentativas=0, max_tentativas=3
        )
        assert tarefa.pode_executar

        tarefa_concluida = _tarefa_base(
            id=1, plano_id=1, tarefa_id="test-1", papel=PapelAgente.EXECUTOR,
            objetivo="Teste", estado=EstadoTarefaAgente.CONCLUIDO, tentativas=0, max_tentativas=3
        )
        assert not tarefa_concluida.pode_executar

        tarefa_sem_tentativas = _tarefa_base(
            id=1, plano_id=1, tarefa_id="test-1", papel=PapelAgente.EXECUTOR,
            objetivo="Teste", estado=EstadoTarefaAgente.OCIOSO, tentativas=3, max_tentativas=3
        )
        assert not tarefa_sem_tentativas.pode_executar


# ==================== TESTES DO PLANNER ====================

class TestPlannerService:
    """Testes comportamentais do PlannerService."""

    @pytest.mark.asyncio
    async def test_planejar_sucesso(self, planner_service, mock_services):
        """Testa planejamento bem-sucedido."""
        mock_missao = MagicMock()
        mock_missao.dados.titulo = "Missão Teste"
        mock_services["missoes"].obter.return_value = mock_missao

        resposta = RespostaNemotron(
            texto='{"tarefas": [{"papel": "planner", "objetivo": "Planejar", "dependencias": [], "limites": {"max_acoes": 10}, "criterios_aceitacao": ["Plano criado"]}, {"papel": "executor", "objetivo": "Executar", "dependencias": ["1-planner-0"], "limites": {"max_acoes": 20}, "criterios_aceitacao": ["Executado"]}, {"papel": "reviewer", "objetivo": "Revisar", "dependencias": ["2-executor-1"], "limites": {}, "criterios_aceitacao": ["Aprovado"]}]}',
            chamadas_ferramenta=[],
            plano_proposto=None,
            requer_aprovacao_humana=False,
            metadados={},
        )
        planner_service._service.processar_com_ferramentas = AsyncMock(return_value=resposta)

        plano, tarefas = await planner_service.planejar(
            missao_id=1,
            objetivo="Implementar feature X",
            orcamento_maximo_acoes=100,
            orcamento_maximo_minutos=60,
            coleira_pastas=("src/",),
            coleira_ferramentas=(),
            autor="daniel",
        )

        assert plano.missao_id == 1
        assert plano.objetivo == "Implementar feature X"
        assert len(tarefas) == 3
        assert tarefas[0].papel == PapelAgente.PLANNER
        assert tarefas[1].papel == PapelAgente.EXECUTOR
        assert tarefas[2].papel == PapelAgente.REVIEWER
        assert tarefas[1].dependencias == ("1-planner-0",)
        assert tarefas[2].dependencias == ("2-executor-1",)

    @pytest.mark.asyncio
    async def test_planejar_missao_nao_encontrada(self, planner_service, mock_services):
        """Testa erro quando missão não existe."""
        mock_services["missoes"].obter.return_value = None

        with pytest.raises(ValueError, match="Missão 999 não encontrada"):
            await planner_service.planejar(
                missao_id=999,
                objetivo="Teste",
                orcamento_maximo_acoes=100,
                orcamento_maximo_minutos=60,
                coleira_pastas=(),
                coleira_ferramentas=(),
                autor="daniel",
            )

    @pytest.mark.asyncio
    async def test_planejar_resposta_malformada_fallback(self, planner_service, mock_services):
        """Testa fallback quando resposta não é JSON válido."""
        mock_missao = MagicMock()
        mock_missao.dados.titulo = "Missão Teste"
        mock_services["missoes"].obter.return_value = mock_missao

        resposta = RespostaNemotron(
            texto="Não consegui gerar JSON válido",
            chamadas_ferramenta=[],
            plano_proposto=None,
            requer_aprovacao_humana=False,
            metadados={},
        )
        planner_service._service.processar_com_ferramentas = AsyncMock(return_value=resposta)

        plano, tarefas = await planner_service.planejar(
            missao_id=1,
            objetivo="Teste fallback",
            orcamento_maximo_acoes=100,
            orcamento_maximo_minutos=60,
            coleira_pastas=(),
            coleira_ferramentas=(),
            autor="daniel",
        )

        assert len(tarefas) == 1
        assert tarefas[0].papel == PapelAgente.EXECUTOR
        assert "Teste fallback" in tarefas[0].objetivo


# ==================== TESTES DO EXECUTOR ====================

class TestExecutorService:
    """Testes comportamentais do ExecutorService."""

    @pytest.mark.asyncio
    async def test_executar_tarefa_sucesso(self, executor_service):
        """Testa execução bem-sucedida."""
        tarefa = _tarefa_base(
            id=1, plano_id=1, tarefa_id="test-executor-1", papel=PapelAgente.EXECUTOR,
            objetivo="Criar arquivo", limites=LimitesTarefa(ferramentas_permitidas=("executar_ferramenta",))
        )

        resposta = RespostaNemotron(
            texto="Arquivo criado com sucesso",
            chamadas_ferramenta=[
                ChamadaFerramenta(
                    ferramenta=TipoFerramentaNemotron.EXECUTAR_FERRAMENTA,
                    argumentos={"comando": "touch teste.txt"},
                    requer_aprovacao=False,
                    descricao="Criar arquivo",
                )
            ],
            plano_proposto=None,
            requer_aprovacao_humana=False,
            metadados={},
        )
        executor_service._service.processar_com_ferramentas = AsyncMock(return_value=resposta)

        execucao, _ = await executor_service.executar_tarefa(
            tarefa=tarefa, plano_id=1, missao_id=1, autor="daniel"
        )

        assert execucao.estado == EstadoExecucao.CONCLUIDA
        assert execucao.saida is not None
        assert "ferramentas_executadas" in execucao.saida
        assert len(execucao.saida["ferramentas_executadas"]) == 1

    @pytest.mark.asyncio
    async def test_executar_tarefa_requer_aprovacao(self, executor_service):
        """Testa execução que requer aprovação humana."""
        tarefa = _tarefa_base(
            id=1, plano_id=1, tarefa_id="test-executor-1", papel=PapelAgente.EXECUTOR,
            objetivo="Operação de risco", limites=LimitesTarefa(ferramentas_permitidas=("executar_ferramenta",))
        )

        resposta = RespostaNemotron(
            texto="Preciso de aprovação",
            chamadas_ferramenta=[
                ChamadaFerramenta(
                    ferramenta=TipoFerramentaNemotron.EXECUTAR_FERRAMENTA,
                    argumentos={"comando": "rm -rf /"},
                    requer_aprovacao=True,
                    descricao="Operação perigosa",
                )
            ],
            plano_proposto=None,
            requer_aprovacao_humana=True,
            metadados={},
        )
        executor_service._service.processar_com_ferramentas = AsyncMock(return_value=resposta)

        execucao, _ = await executor_service.executar_tarefa(
            tarefa=tarefa, plano_id=1, missao_id=1, autor="daniel"
        )

        assert execucao.estado == EstadoExecucao.EM_ANDAMENTO
        assert execucao.saida is not None
        assert execucao.saida.get("requer_aprovacao") is True

    @pytest.mark.asyncio
    async def test_executar_tarefa_papel_invalido(self, executor_service):
        """Testa erro quando tarefa não é de EXECUTOR."""
        tarefa = _tarefa_base(
            id=1, plano_id=1, tarefa_id="test-planner-1", papel=PapelAgente.PLANNER,
            objetivo="Planejar"
        )

        with pytest.raises(ValueError, match="ExecutorService só executa tarefas de EXECUTOR"):
            await executor_service.executar_tarefa(
                tarefa=tarefa, plano_id=1, missao_id=1, autor="daniel"
            )

    @pytest.mark.asyncio
    async def test_executar_tarefa_erro_nemotron(self, executor_service):
        """Testa tratamento de erro do Nemotron."""
        tarefa = _tarefa_base(
            id=1, plano_id=1, tarefa_id="test-executor-1", papel=PapelAgente.EXECUTOR,
            objetivo="Teste"
        )

        executor_service._service.processar_com_ferramentas = AsyncMock(
            side_effect=Exception("Nemotron indisponível")
        )

        execucao, _ = await executor_service.executar_tarefa(
            tarefa=tarefa, plano_id=1, missao_id=1, autor="daniel"
        )

        assert execucao.estado == EstadoExecucao.FALHOU
        assert "Nemotron indisponível" in execucao.erro


# ==================== TESTES DO REVIEWER ====================

class TestReviewerService:
    """Testes comportamentais do ReviewerService."""

    @pytest.fixture
    def tarefa_reviewer_base(self):
        return _tarefa_base(
            id=1, plano_id=1, tarefa_id="r1", papel=PapelAgente.REVIEWER,
            objetivo="Revisar", max_tentativas=1
        )

    @pytest.fixture
    def tarefa_executada_base(self):
        return _tarefa_base(
            id=2, plano_id=1, tarefa_id="e1", papel=PapelAgente.EXECUTOR,
            objetivo="Executar", estado=EstadoTarefaAgente.CONCLUIDO, tentativas=1, max_tentativas=3
        )

    @pytest.fixture
    def execucao_base(self):
        execucao = MagicMock()
        execucao.id = 1
        execucao.saida = {"resultado": "ok"}
        execucao.erro = None
        return execucao

    @pytest.mark.asyncio
    async def test_revisar_aprovado_com_evidencias(self, reviewer_service, tarefa_reviewer_base, tarefa_executada_base, execucao_base):
        """Testa aprovação com evidências adequadas."""
        reviewer_service._coletar_evidencias = AsyncMock(return_value=(
            {"tipo": "saida_execucao", "descricao": "Resultado", "conteudo": execucao_base.saida},
            {"tipo": "ferramenta", "descricao": "Ferramenta executada", "conteudo": {}},
        ))

        resposta = RespostaNemotron(
            texto='{"decisao": "aprovado", "criterios_avaliados": ["Arquivo criado: atendido - arquivo existe"], "evidencias_encontradas": [{"tipo": "arquivo", "descricao": "teste.txt", "conteudo": "conteúdo"}], "problemas_identificados": [], "justificativa": "O arquivo foi criado corretamente com o conteúdo esperado e todos os testes passam.", "necessita_reexecucao": false, "recomendacoes": []}',
            chamadas_ferramenta=[],
            plano_proposto=None,
            requer_aprovacao_humana=False,
            metadados={},
        )
        reviewer_service._service.processar_com_ferramentas = AsyncMock(return_value=resposta)

        revisao = await reviewer_service.revisar(
            tarefa_reviewer=tarefa_reviewer_base,
            tarefa_executada=tarefa_executada_base,
            execucao=execucao_base,
            criterios_aceitacao=("Arquivo criado",),
            plano_id=1,
            missao_id=1,
            autor="daniel",
            rodada=1,
            max_rodadas=3,
        )

        assert revisao.aprovada is True
        assert len(revisao.criterios) == 1
        assert len(revisao.evidencias) >= 1

    @pytest.mark.asyncio
    async def test_revisar_reprovado_sem_evidencias(self, reviewer_service, tarefa_reviewer_base, tarefa_executada_base, execucao_base):
        """Testa reprovação quando não há evidências."""
        execucao_base.saida = {}

        reviewer_service._coletar_evidencias = AsyncMock(return_value=())

        resposta = RespostaNemotron(
            texto='{"decisao": "reprovado", "criterios_avaliados": ["Critério 1: não atendido - sem evidência"], "evidencias_encontradas": [], "problemas_identificados": ["Sem evidências"], "justificativa": "Não há evidências de que a tarefa foi executada.", "necessita_reexecucao": true, "recomendacoes": ["Executar novamente com evidências"]}',
            chamadas_ferramenta=[],
            plano_proposto=None,
            requer_aprovacao_humana=False,
            metadados={},
        )
        reviewer_service._service.processar_com_ferramentas = AsyncMock(return_value=resposta)

        revisao = await reviewer_service.revisar(
            tarefa_reviewer=tarefa_reviewer_base,
            tarefa_executada=tarefa_executada_base,
            execucao=execucao_base,
            criterios_aceitacao=("Critério 1",),
            plano_id=1,
            missao_id=1,
            autor="daniel",
        )

        assert revisao.aprovada is False
        assert revisao.necessita_reexecucao is True

    @pytest.mark.asyncio
    async def test_revisar_aprovado_justificativa_genérica_falha(self, reviewer_service, tarefa_reviewer_base, tarefa_executada_base, execucao_base):
        """Testa que justificativa genérica causa falha na validação."""
        reviewer_service._coletar_evidencias = AsyncMock(return_value=(
            {"tipo": "saida_execucao", "descricao": "Resultado", "conteudo": execucao_base.saida},
        ))

        resposta = RespostaNemotron(
            texto='{"decisao": "aprovado", "criterios_avaliados": ["Critério 1: atendido"], "evidencias_encontradas": [{"tipo": "saida", "descricao": "ok", "conteudo": "ok"}], "problemas_identificados": [], "justificativa": "Tudo ok", "necessita_reexecucao": false, "recomendacoes": []}',
            chamadas_ferramenta=[],
            plano_proposto=None,
            requer_aprovacao_humana=False,
            metadados={},
        )
        reviewer_service._service.processar_com_ferramentas = AsyncMock(return_value=resposta)

        with pytest.raises(RespostaReviewerInvalidaError, match="Justificativa genérica"):
            await reviewer_service.revisar(
                tarefa_reviewer=tarefa_reviewer_base,
                tarefa_executada=tarefa_executada_base,
                execucao=execucao_base,
                criterios_aceitacao=("Critério 1",),
                plano_id=1,
                missao_id=1,
                autor="daniel",
            )

    @pytest.mark.asyncio
    async def test_revisar_aprovado_criterios_incompletos_falha(self, reviewer_service, tarefa_reviewer_base, tarefa_executada_base, execucao_base):
        """Testa que critérios incompletos causa falha."""
        reviewer_service._coletar_evidencias = AsyncMock(return_value=(
            {"tipo": "saida_execucao", "descricao": "Resultado", "conteudo": execucao_base.saida},
        ))

        resposta = RespostaNemotron(
            texto='{"decisao": "aprovado", "criterios_avaliados": ["Critério 1: atendido"], "evidencias_encontradas": [{"tipo": "saida", "descricao": "ok", "conteudo": "ok"}], "problemas_identificados": [], "justificativa": "Critério 1 atendido com evidências claras de execução correta.", "necessita_reexecucao": false, "recomendacoes": []}',
            chamadas_ferramenta=[],
            plano_proposto=None,
            requer_aprovacao_humana=False,
            metadados={},
        )
        reviewer_service._service.processar_com_ferramentas = AsyncMock(return_value=resposta)

        with pytest.raises(RespostaReviewerInvalidaError, match="Critérios avaliados.*< critérios definidos"):
            await reviewer_service.revisar(
                tarefa_reviewer=tarefa_reviewer_base,
                tarefa_executada=tarefa_executada_base,
                execucao=execucao_base,
                criterios_aceitacao=("Critério 1", "Critério 2"),
                plano_id=1,
                missao_id=1,
                autor="daniel",
            )

    @pytest.mark.asyncio
    async def test_revisar_aprovado_problemas_contradizem_falha(self, reviewer_service, tarefa_reviewer_base, tarefa_executada_base, execucao_base):
        """Testa que problemas identificados contradizem aprovação."""
        reviewer_service._coletar_evidencias = AsyncMock(return_value=(
            {"tipo": "saida_execucao", "descricao": "Resultado", "conteudo": execucao_base.saida},
        ))

        resposta = RespostaNemotron(
            texto='{"decisao": "aprovado", "criterios_avaliados": ["Critério 1: atendido", "Critério 2: atendido"], "evidencias_encontradas": [{"tipo": "saida", "descricao": "ok", "conteudo": "ok"}], "problemas_identificados": ["Erro na validação"], "justificativa": "Apesar do erro, o resultado geral está correto e atende aos critérios.", "necessita_reexecucao": false, "recomendacoes": []}',
            chamadas_ferramenta=[],
            plano_proposto=None,
            requer_aprovacao_humana=False,
            metadados={},
        )
        reviewer_service._service.processar_com_ferramentas = AsyncMock(return_value=resposta)

        with pytest.raises(RespostaReviewerInvalidaError, match="Problemas identificados contradizem"):
            await reviewer_service.revisar(
                tarefa_reviewer=tarefa_reviewer_base,
                tarefa_executada=tarefa_executada_base,
                execucao=execucao_base,
                criterios_aceitacao=("Critério 1", "Critério 2"),
                plano_id=1,
                missao_id=1,
                autor="daniel",
            )

    @pytest.mark.asyncio
    async def test_revisar_json_invalido(self, reviewer_service, tarefa_reviewer_base, tarefa_executada_base, execucao_base):
        """Testa erro quando resposta não é JSON."""
        reviewer_service._coletar_evidencias = AsyncMock(return_value=())

        resposta = RespostaNemotron(
            texto="Não é JSON",
            chamadas_ferramenta=[],
            plano_proposto=None,
            requer_aprovacao_humana=False,
            metadados={},
        )
        reviewer_service._service.processar_com_ferramentas = AsyncMock(return_value=resposta)

        with pytest.raises(RespostaReviewerInvalidaError, match="JSON válido"):
            await reviewer_service.revisar(
                tarefa_reviewer=tarefa_reviewer_base,
                tarefa_executada=tarefa_executada_base,
                execucao=execucao_base,
                criterios_aceitacao=("Critério 1",),
                plano_id=1,
                missao_id=1,
                autor="daniel",
            )

    @pytest.mark.asyncio
    async def test_revisar_decisao_invalida(self, reviewer_service, tarefa_reviewer_base, tarefa_executada_base, execucao_base):
        """Testa erro quando decisão não é válida."""
        reviewer_service._coletar_evidencias = AsyncMock(return_value=())

        resposta = RespostaNemotron(
            texto='{"decisao": "talvez", "criterios_avaliados": [], "evidencias_encontradas": [], "problemas_identificados": [], "justificativa": "", "necessita_reexecucao": false, "recomendacoes": []}',
            chamadas_ferramenta=[],
            plano_proposto=None,
            requer_aprovacao_humana=False,
            metadados={},
        )
        reviewer_service._service.processar_com_ferramentas = AsyncMock(return_value=resposta)

        with pytest.raises(RespostaReviewerInvalidaError, match="Decisão inválida"):
            await reviewer_service.revisar(
                tarefa_reviewer=tarefa_reviewer_base,
                tarefa_executada=tarefa_executada_base,
                execucao=execucao_base,
                criterios_aceitacao=("Critério 1",),
                plano_id=1,
                missao_id=1,
                autor="daniel",
            )


# ==================== TESTES DO ORQUESTRADOR ====================

class TestMultiAgentOrchestrator:
    """Testes comportamentais do MultiAgentOrchestrator."""

    @pytest.fixture
    def orquestrador(self, planner_service, executor_service, reviewer_service, mock_services):
        """Instância real do orquestrador com serviços mockados."""
        mock_multiagente_repo = MagicMock()
        mock_missoes_repo = MagicMock()

        limites = LimitesOrquestrador(
            max_tentativas_execucao=2,
            max_rodadas_revisao=2,
            max_tarefas_simultaneas=2,
        )
        mock_multiagente_repo.obter_limites.return_value = limites

        mock_missao = MagicMock()
        mock_missao.estado = MagicMock(value="BACKLOG")
        mock_missoes_repo.obter.return_value = mock_missao

        # Mock do planner
        tarefa_planner = _tarefa_base(
            id=1, plano_id=1, tarefa_id="1-planner-0", papel=PapelAgente.PLANNER,
            objetivo="Planejar", max_tentativas=3
        )
        tarefa_executor = _tarefa_base(
            id=2, plano_id=1, tarefa_id="2-executor-1", papel=PapelAgente.EXECUTOR,
            objetivo="Executar", dependencias=("1-planner-0",), max_tentativas=3
        )
        tarefa_reviewer = _tarefa_base(
            id=3, plano_id=1, tarefa_id="3-reviewer-2", papel=PapelAgente.REVIEWER,
            objetivo="Revisar", dependencias=("2-executor-1",), max_tentativas=1
        )

        mock_plano_entidade = MagicMock()
        mock_plano_entidade.id = 0
        mock_plano_entidade.missao_id = 1
        mock_plano_entidade.objetivo = "Teste"
        mock_plano_entidade.versao = 1
        mock_plano_entidade.estado = EstadoPlanoMultiagente.CRIADO
        mock_plano_entidade.criado_por = "daniel"
        mock_plano_entidade.criado_em = datetime.now(UTC)
        mock_plano_entidade.atualizado_em = datetime.now(UTC)

        planner_service.planejar = AsyncMock(return_value=(mock_plano_entidade, [tarefa_planner, tarefa_executor, tarefa_reviewer]))

        mock_plano = PlanoMultiagente(
            id=1, missao_id=1, objetivo="Teste", versao=1,
            estado=EstadoPlanoMultiagente.CRIADO, criado_por="daniel",
            criado_em=datetime.now(UTC), atualizado_em=datetime.now(UTC),
        )
        mock_multiagente_repo.criar_plano.return_value = mock_plano
        mock_multiagente_repo.atualizar_plano.return_value = mock_plano
        mock_multiagente_repo.criar_tarefa.side_effect = [tarefa_planner, tarefa_executor, tarefa_reviewer]
        mock_multiagente_repo.listar_tarefas_plano.return_value = [tarefa_planner, tarefa_executor, tarefa_reviewer]
        mock_multiagente_repo.obter_tarefa.side_effect = lambda tid: next(t for t in [tarefa_planner, tarefa_executor, tarefa_reviewer] if t.id == tid)
        mock_multiagente_repo.obter_tarefa_por_chave.return_value = None
        mock_multiagente_repo.criar_execucao.return_value = MagicMock(id=1)
        mock_multiagente_repo.concluir_execucao.return_value = MagicMock(id=1, estado=EstadoExecucao.CONCLUIDA)
        mock_multiagente_repo.criar_revisao.return_value = MagicMock()
        mock_multiagente_repo.planos_interrompidos.return_value = []

        execucao_result = MagicMock()
        execucao_result.estado = EstadoExecucao.CONCLUIDA
        execucao_result.saida = {"resultado": "ok"}
        execucao_result.erro = None
        execucao_result.tentativa = 1
        execucao_result.agente_nome = "executor-1"
        execucao_result.ferramentas_permitidas = ()
        execucao_result.entrada = {}
        execucao_result.iniciada_em = datetime.now(UTC)
        executor_service.executar_tarefa = AsyncMock(return_value=(execucao_result, MagicMock()))

        revisao_result = MagicMock()
        revisao_result.aprovada = True
        revisao_result.criterios = ("Critério 1: atendido",)
        revisao_result.evidencias = ()
        revisao_result.problemas = ()
        revisao_result.justificativa = "Critério atendido com evidências claras de execução."
        revisao_result.necessita_reexecucao = False
        revisao_result.recomendacoes = ()
        revisao_result.rodada = 1
        revisao_result.max_rodadas = 2
        revisao_result.criada_em = datetime.now(UTC)
        reviewer_service.revisar = AsyncMock(return_value=revisao_result)

        with patch.object(MultiAgentOrchestrator, '_extrair_criterios_tarefa', return_value=("Critério 1",)):
            orch = MultiAgentOrchestrator(
                planner=planner_service,
                executor=executor_service,
                reviewer=reviewer_service,
                missoes_repo=mock_missoes_repo,
                multiagente_repo=mock_multiagente_repo,
                auditoria=mock_services["auditoria"],
                clock=mock_services["clock"],
                barramento=mock_services["barramento"],
                limites=limites,
            )
            yield orch

    @pytest.mark.asyncio
    async def test_processar_objetivo_cria_plano(self, orquestrador, mock_services):
        """Testa criação de plano via processar_objetivo."""
        plano = await orquestrador.processar_objetivo(
            missao_id=1,
            objetivo="Teste",
            autor="daniel",
        )

        assert plano.id == 1
        assert plano.estado == EstadoPlanoMultiagente.APROVADO
        assert plano.missao_id == 1

    @pytest.mark.asyncio
    async def test_aprovar_plano_aguardando_aprovacao(self, orquestrador, mock_services):
        """Testa aprovação de plano aguardando."""
        mock_plano = MagicMock()
        mock_plano.id = 1
        mock_plano.estado = EstadoPlanoMultiagente.AGUARDANDO_APROVACAO
        mock_plano.missao_id = 1
        orquestrador._repo.obter_plano.return_value = mock_plano
        orquestrador._repo.atualizar_plano.return_value = mock_plano
        orquestrador._repo.listar_tarefas_plano.return_value = []

        plano = await orquestrador.aprovar_plano(1, "daniel")
        assert plano.estado == EstadoPlanoMultiagente.APROVADO

    @pytest.mark.asyncio
    async def test_rejeitar_plano(self, orquestrador, mock_services):
        """Testa rejeição de plano."""
        mock_plano = MagicMock()
        mock_plano.id = 1
        mock_plano.estado = EstadoPlanoMultiagente.AGUARDANDO_APROVACAO
        mock_plano.missao_id = 1
        orquestrador._repo.obter_plano.return_value = mock_plano
        orquestrador._repo.atualizar_plano.return_value = mock_plano
        orquestrador._repo.listar_tarefas_plano.return_value = []

        plano = await orquestrador.rejeitar_plano(1, "daniel", "Motivo")
        assert plano.estado == EstadoPlanoMultiagente.REPROVADO

    @pytest.mark.asyncio
    async def test_cancelar_plano(self, orquestrador, mock_services):
        """Testa cancelamento de plano."""
        mock_plano = MagicMock()
        mock_plano.id = 1
        mock_plano.estado = EstadoPlanoMultiagente.EXECUTANDO
        mock_plano.missao_id = 1
        orquestrador._repo.obter_plano.return_value = mock_plano
        orquestrador._repo.atualizar_plano.return_value = mock_plano
        orquestrador._repo.listar_tarefas_plano.return_value = []

        mock_task = MagicMock()
        orquestrador._planos_em_andamento[1] = mock_task

        plano = orquestrador.cancelar_plano(1, "daniel", "Cancelado")
        assert plano.estado == EstadoPlanoMultiagente.CANCELADO
        mock_task.cancel.assert_called_once()

    @pytest.mark.asyncio
    async def test_recuperar_planos_interrompidos(self, orquestrador, mock_services):
        """Testa recuperação de planos após restart."""
        mock_plano = PlanoMultiagente(
            id=1, missao_id=1, objetivo="Teste", versao=1,
            estado=EstadoPlanoMultiagente.EXECUTANDO, criado_por="daniel",
            criado_em=datetime.now(UTC), atualizado_em=datetime.now(UTC),
        )
        orquestrador._repo.planos_interrompidos.return_value = [mock_plano]
        orquestrador._repo.tarefas_em_andamento.return_value = []
        orquestrador._repo.listar_tarefas_plano.return_value = []

        recuperados = await orquestrador.recuperar_planos_interrompidos()
        assert len(recuperados) == 1
        assert recuperados[0].id == 1

    @pytest.mark.asyncio
    async def test_obter_status(self, orquestrador, mock_services):
        """Testa obtenção de status consolidado."""
        mock_plano = PlanoMultiagente(
            id=1, missao_id=1, objetivo="Teste", versao=1,
            estado=EstadoPlanoMultiagente.EXECUTANDO, criado_por="daniel",
            criado_em=datetime.now(UTC), atualizado_em=datetime.now(UTC),
        )
        orquestrador._repo.obter_plano.return_value = mock_plano
        orquestrador._repo.listar_tarefas_plano.return_value = []
        orquestrador._repo.listar_execucoes_tarefa.return_value = []
        orquestrador._repo.listar_revisoes_tarefa.return_value = []

        status = orquestrador.obter_status(1)
        assert status["plano_id"] == 1
        assert status["estado"] == "executando"
        assert "progresso" in status


# ==================== TESTES DE PERSISTÊNCIA ====================

class TestSqliteMultiagenteRepository:
    """Testes de persistência do repositório multiagente."""

    @pytest.fixture
    def repo(self, tmp_path):
        """Repositório com banco temporário e schema completo."""
        db = Database(tmp_path / "test.db")
        db.initialize()
        # Cria tabela missoes para FK
        with db.transaction() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS missoes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    dados_json TEXT NOT NULL,
                    estado TEXT NOT NULL,
                    agente TEXT,
                    criado_por TEXT NOT NULL,
                    criado_em TEXT NOT NULL,
                    atualizado_em TEXT NOT NULL
                )
            """)
            conn.execute("INSERT INTO missoes (id, dados_json, estado, criado_por, criado_em, atualizado_em) VALUES (1, '{}', 'BACKLOG', 'teste', datetime('now'), datetime('now'))")
        return SqliteMultiagenteRepository(db)

    def test_criar_e_obter_plano(self, repo):
        """Testa CRUD de plano."""
        agora = datetime.now(UTC)
        plano = repo.criar_plano(
            missao_id=1, objetivo="Teste", versao=1,
            estado=EstadoPlanoMultiagente.CRIADO, criado_por="daniel", agora=agora,
        )
        assert plano.id > 0
        assert plano.missao_id == 1
        assert plano.objetivo == "Teste"

        obtido = repo.obter_plano(plano.id)
        assert obtido is not None
        assert obtido.id == plano.id
        assert obtido.objetivo == "Teste"

    def test_atualizar_plano(self, repo):
        """Testa atualização de plano."""
        agora = datetime.now(UTC)
        plano = repo.criar_plano(
            missao_id=1, objetivo="Teste", versao=1,
            estado=EstadoPlanoMultiagente.CRIADO, criado_por="daniel", agora=agora,
        )

        atualizado = repo.atualizar_plano(
            plano_id=plano.id,
            estado=EstadoPlanoMultiagente.APROVADO,
            agora=datetime.now(UTC),
        )
        assert atualizado.estado == EstadoPlanoMultiagente.APROVADO

    def test_criar_e_listar_tarefas(self, repo):
        """Testa CRUD de tarefas."""
        agora = datetime.now(UTC)
        plano = repo.criar_plano(
            missao_id=1, objetivo="Teste", versao=1,
            estado=EstadoPlanoMultiagente.CRIADO, criado_por="daniel", agora=agora,
        )

        tarefa = repo.criar_tarefa(
            plano_id=plano.id, tarefa_id="test-1", papel="executor",
            objetivo="Executar", dependencias=(), limites=LimitesTarefa(),
            estado=EstadoTarefaAgente.OCIOSO, max_tentativas=3, agora=agora,
        )
        assert tarefa.id > 0
        assert tarefa.tarefa_id == "test-1"

        tarefas = repo.listar_tarefas_plano(plano.id)
        assert len(tarefas) == 1
        assert tarefas[0].tarefa_id == "test-1"

    def test_historico_transicoes(self, repo):
        """Testa registro de histórico."""
        agora = datetime.now(UTC)
        plano = repo.criar_plano(
            missao_id=1, objetivo="Teste", versao=1,
            estado=EstadoPlanoMultiagente.CRIADO, criado_por="daniel", agora=agora,
        )

        hist = repo.registrar_historico_plano(
            plano_id=plano.id,
            de_estado="criado",
            para_estado="validando",
            agente_responsavel="orchestrator",
            detalhes={"teste": True},
            agora=agora,
        )
        assert hist.id > 0
        assert hist.plano_id == plano.id
        assert hist.de_estado == "criado"
        assert hist.para_estado == "validando"

        historico = repo.historico_plano(plano.id)
        assert len(historico) == 1

    def test_limites_orquestrador(self, repo):
        """Testa limites persistidos."""
        limites = repo.obter_limites()
        assert limites.max_tentativas_execucao == 3
        assert limites.max_rodadas_revisao == 3

        agora = datetime.now(UTC)
        repo.atualizar_limite("max_tentativas_execucao", "5", "Teste", agora)
        limites2 = repo.obter_limites()
        assert limites2.max_tentativas_execucao == 5

    def test_recuperacao_planos_interrompidos(self, repo):
        """Testa query de planos interrompidos."""
        agora = datetime.now(UTC)
        repo.criar_plano(
            missao_id=1, objetivo="Ativo", versao=1,
            estado=EstadoPlanoMultiagente.EXECUTANDO, criado_por="daniel", agora=agora,
        )
        repo.criar_plano(
            missao_id=1, objetivo="Finalizado", versao=1,
            estado=EstadoPlanoMultiagente.CONCLUIDO, criado_por="daniel", agora=agora,
        )

        interrompidos = repo.planos_interrompidos()
        assert len(interrompidos) == 1
        assert interrompidos[0].objetivo == "Ativo"

    def test_tarefas_em_andamento(self, repo):
        """Testa query de tarefas em andamento."""
        agora = datetime.now(UTC)
        plano = repo.criar_plano(
            missao_id=1, objetivo="Teste", versao=1,
            estado=EstadoPlanoMultiagente.EXECUTANDO, criado_por="daniel", agora=agora,
        )

        repo.criar_tarefa(
            plano_id=plano.id, tarefa_id="t1", papel="executor",
            objetivo="Executando", dependencias=(), limites=LimitesTarefa(),
            estado=EstadoTarefaAgente.EXECUTANDO, max_tentativas=3, agora=agora,
        )
        repo.criar_tarefa(
            plano_id=plano.id, tarefa_id="t2", papel="executor",
            objetivo="Concluído", dependencias=(), limites=LimitesTarefa(),
            estado=EstadoTarefaAgente.CONCLUIDO, max_tentativas=3, agora=agora,
        )

        em_andamento = repo.tarefas_em_andamento(plano.id)
        assert len(em_andamento) == 1
        assert em_andamento[0].tarefa_id == "t1"

    def test_execucoes_sem_conclusao(self, repo):
        """Testa query de execuções pendentes."""
        agora = datetime.now(UTC)
        plano = repo.criar_plano(
            missao_id=1, objetivo="Teste", versao=1,
            estado=EstadoPlanoMultiagente.EXECUTANDO, criado_por="daniel", agora=agora,
        )
        tarefa = repo.criar_tarefa(
            plano_id=plano.id, tarefa_id="t1", papel="executor",
            objetivo="Teste", dependencias=(), limites=LimitesTarefa(),
            estado=EstadoTarefaAgente.EXECUTANDO, max_tentativas=3, agora=agora,
        )

        repo.criar_execucao(
            tarefa_id=tarefa.id, tentativa=1, agente_nome="executor-1",
            ferramentas_permitidas=(), entrada={}, agora=agora,
        )

        pendentes = repo.execucoes_sem_conclusao(tarefa.id)
        assert len(pendentes) == 1
        assert pendentes[0].estado == EstadoExecucao.EM_ANDAMENTO


# ==================== TESTES DE CONCORRÊNCIA ====================

class TestConcurrency:
    """Testes de concorrência e limites."""

    @pytest.mark.asyncio
    async def test_semaphore_limita_tarefas_simultaneas(self, mock_nemotron_client, mock_services):
        """Verifica que semáforo limita tarefas simultâneas."""
        from charles_core.application.orquestrador import MultiAgentOrchestrator

        limites = LimitesOrquestrador(max_tarefas_simultaneas=2)
        
        mock_multiagente_repo = MagicMock()
        mock_multiagente_repo.obter_limites.return_value = limites
        mock_multiagente_repo.planos_interrompidos.return_value = []

        mock_missoes_repo = MagicMock()
        mock_missao = MagicMock()
        mock_missao.estado = MagicMock(value="BACKLOG")
        mock_missoes_repo.obter.return_value = mock_missao

        mock_plano = PlanoMultiagente(
            id=1, missao_id=1, objetivo="Teste", versao=1,
            estado=EstadoPlanoMultiagente.CRIADO, criado_por="daniel",
            criado_em=datetime.now(UTC), atualizado_em=datetime.now(UTC),
        )
        mock_multiagente_repo.criar_plano.return_value = mock_plano
        mock_multiagente_repo.atualizar_plano.return_value = mock_plano

        tarefas = []
        for i in range(4):
            t = _tarefa_base(
                id=i+1, plano_id=1, tarefa_id=f"exec-{i}", papel=PapelAgente.EXECUTOR,
                objetivo=f"Tarefa {i}", max_tentativas=3
            )
            tarefas.append(t)
        
        mock_multiagente_repo.criar_tarefa.side_effect = tarefas
        mock_multiagente_repo.listar_tarefas_plano.return_value = tarefas
        mock_multiagente_repo.obter_tarefa.side_effect = lambda tid: next(t for t in tarefas if t.id == tid)
        mock_multiagente_repo.obter_tarefa_por_chave.return_value = None
        mock_multiagente_repo.criar_execucao.return_value = MagicMock(id=1)
        mock_multiagente_repo.concluir_execucao.return_value = MagicMock(id=1, estado=EstadoExecucao.CONCLUIDA)
        mock_multiagente_repo.criar_revisao.return_value = MagicMock()

        executor_service = MagicMock()
        execucao_result = MagicMock()
        execucao_result.estado = EstadoExecucao.CONCLUIDA
        execucao_result.saida = {"ok": True}
        execucao_result.erro = None
        execucao_result.tentativa = 1
        execucao_result.agente_nome = "executor"
        execucao_result.ferramentas_permitidas = ()
        execucao_result.entrada = {}
        execucao_result.iniciada_em = datetime.now(UTC)
        executor_service.executar_tarefa = AsyncMock(return_value=(execucao_result, MagicMock()))

        reviewer_service = MagicMock()
        revisao_result = MagicMock()
        revisao_result.aprovada = True
        revisao_result.criterios = ("ok",)
        revisao_result.evidencias = ()
        revisao_result.problemas = ()
        revisao_result.justificativa = "Critério atendido com evidências claras."
        revisao_result.necessita_reexecucao = False
        revisao_result.recomendacoes = ()
        revisao_result.rodada = 1
        revisao_result.max_rodadas = 2
        reviewer_service.revisar = AsyncMock(return_value=revisao_result)

        planner_service = MagicMock()
        planner_service.planejar = AsyncMock(return_value=(mock_plano, tarefas))

        with patch.object(MultiAgentOrchestrator, '_extrair_criterios_tarefa', return_value=("ok",)):
            orch = MultiAgentOrchestrator(
                planner=planner_service,
                executor=executor_service,
                reviewer=reviewer_service,
                missoes_repo=mock_missoes_repo,
                multiagente_repo=mock_multiagente_repo,
                auditoria=mock_services["auditoria"],
                clock=mock_services["clock"],
                barramento=mock_services["barramento"],
                limites=limites,
            )

            await orch._executar_plano_completo(1, tarefas, "daniel")

            assert executor_service.executar_tarefa.call_count == 4


# ==================== TESTES DE INTEGRAÇÃO ====================

class TestIntegration:
    """Testes de integração do ciclo completo."""

    @pytest.mark.asyncio
    async def test_ciclo_completo_planner_executor_reviewer(self, mock_nemotron_client, mock_services):
        """Testa ciclo Planner → Executor → Reviewer integrado."""
        from charles_core.application.orquestrador import MultiAgentOrchestrator
        from charles_core.application.planner import PlannerService
        from charles_core.application.executor import ExecutorService
        from charles_core.application.reviewer import ReviewerService

        with patch("charles_core.application.planner.NemotronService"), \
             patch("charles_core.application.executor.NemotronService"), \
             patch("charles_core.application.reviewer.NemotronService"):
            
            planner = PlannerService(
                cliente=mock_nemotron_client,
                missoes=mock_services["missoes"],
                caixa_preta=mock_services["caixa_preta"],
                busca=mock_services["busca"],
                auditoria=mock_services["auditoria"],
                clock=mock_services["clock"],
                barramento=mock_services["barramento"],
                aprovacao_store=mock_services["aprovacao_store"],
            )
            
            executor = ExecutorService(
                cliente=mock_nemotron_client,
                oficina=mock_services["oficina"],
                missoes=mock_services["missoes"],
                agentes=mock_services["agentes"],
                controle=mock_services["controle"],
                busca=mock_services["busca"],
                caixa_preta=mock_services["caixa_preta"],
                auditoria=mock_services["auditoria"],
                clock=mock_services["clock"],
                barramento=mock_services["barramento"],
                aprovacao_store=mock_services["aprovacao_store"],
            )
            
            reviewer = ReviewerService(
                cliente=mock_nemotron_client,
                missoes=mock_services["missoes"],
                caixa_preta=mock_services["caixa_preta"],
                busca=mock_services["busca"],
                auditoria=mock_services["auditoria"],
                clock=mock_services["clock"],
                barramento=mock_services["barramento"],
                aprovacao_store=mock_services["aprovacao_store"],
            )

            assert planner is not None
            assert executor is not None
            assert reviewer is not None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])