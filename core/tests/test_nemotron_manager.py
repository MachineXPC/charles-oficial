"""Testes do NemotronManager e agentes especializados."""

from __future__ import annotations

from charles_core.application.nemotron_manager import (
    EstadoAgente,
    LimitesAgente,
    PapelAgente,
    PlanoMissao,
    TarefaAgente,
)
from charles_core.domain.nemotron import TipoFerramentaNemotron


def test_papel_agente_enum() -> None:
    assert PapelAgente.PLANNER.value == "planner"
    assert PapelAgente.EXECUTOR.value == "executor"
    assert PapelAgente.REVIEWER.value == "reviewer"


def test_estado_agente_enum() -> None:
    assert EstadoAgente.OCIOSO.value == "ocioso"
    assert EstadoAgente.PLANEJANDO.value == "planejando"
    assert EstadoAgente.EXECUTANDO.value == "executando"
    assert EstadoAgente.AGUARDANDO_APROVACAO.value == "aguardando_aprovacao"
    assert EstadoAgente.CONCLUIDO.value == "concluido"
    assert EstadoAgente.FALHOU.value == "falhou"


def test_limites_agente_padrao() -> None:
    limites = LimitesAgente()
    assert limites.max_acoes == 50
    assert limites.max_minutos == 30
    assert limites.escopo_arquivos == ()
    assert limites.ferramentas_permitidas == ()


def test_limites_agente_personalizado() -> None:
    limites = LimitesAgente(
        max_acoes=100,
        max_minutos=60,
        escopo_arquivos=("src/", "tests/"),
        ferramentas_permitidas=(
            TipoFerramentaNemotron.LER_CONTEXTO,
            TipoFerramentaNemotron.EXECUTAR_FERRAMENTA,
        ),
    )
    assert limites.max_acoes == 100
    assert limites.max_minutos == 60
    assert limites.escopo_arquivos == ("src/", "tests/")
    assert limites.ferramentas_permitidas == (
        TipoFerramentaNemotron.LER_CONTEXTO,
        TipoFerramentaNemotron.EXECUTAR_FERRAMENTA,
    )


def test_tarefa_agente_criacao() -> None:
    tarefa = TarefaAgente(
        id="tarefa-1",
        papel=PapelAgente.EXECUTOR,
        objetivo="Implementar funcionalidade X",
        dependencias=("tarefa-0",),
        limites=LimitesAgente(max_acoes=20, max_minutos=15),
    )
    assert tarefa.id == "tarefa-1"
    assert tarefa.papel == PapelAgente.EXECUTOR
    assert tarefa.objetivo == "Implementar funcionalidade X"
    assert tarefa.dependencias == ("tarefa-0",)
    assert tarefa.estado == EstadoAgente.OCIOSO
    assert tarefa.iniciada_em is None
    assert tarefa.concluida_em is None
    assert tarefa.resultado is None
    assert tarefa.erro is None


def test_plano_missao_criacao() -> None:
    tarefas = (
        TarefaAgente(id="1", papel=PapelAgente.PLANNER, objetivo="Planejar"),
        TarefaAgente(id="2", papel=PapelAgente.EXECUTOR, objetivo="Executar", dependencias=("1",)),
        TarefaAgente(id="3", papel=PapelAgente.REVIEWER, objetivo="Revisar", dependencias=("2",)),
    )
    plano = PlanoMissao(missao_id=42, objetivo="Objetivo da missão", tarefas=tarefas)
    assert plano.missao_id == 42
    assert plano.objetivo == "Objetivo da missão"
    assert len(plano.tarefas) == 3
    assert plano.tarefas[0].id == "1"
    assert plano.tarefas[1].dependencias == ("1",)
    assert plano.tarefas[2].dependencias == ("2",)


def test_tarefa_dependencias_topologicas() -> None:
    """Verifica que as dependências formam uma ordem topológica válida."""
    tarefas = (
        TarefaAgente(id="1", papel=PapelAgente.PLANNER, objetivo="Planejar"),
        TarefaAgente(id="2", papel=PapelAgente.EXECUTOR, objetivo="Executar", dependencias=("1",)),
        TarefaAgente(id="3", papel=PapelAgente.REVIEWER, objetivo="Revisar", dependencias=("2",)),
    )

    # Verifica ordem: 1 -> 2 -> 3
    assert tarefas[0].dependencias == ()
    assert tarefas[1].dependencias == ("1",)
    assert tarefas[2].dependencias == ("2",)

    # Verifica que não há ciclos
    ids = {t.id for t in tarefas}
    for t in tarefas:
        for dep in t.dependencias:
            assert dep in ids
            assert dep != t.id  # não depende de si mesmo
