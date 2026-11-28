"""V3, etapa 5a: domínio das missões (transições, coleira, detector, ciclos) e o repositório."""

from __future__ import annotations

import itertools
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from charles_core.application.busca import BuscaService
from charles_core.domain.busca import Fonte
from charles_core.domain.errors import ValidationFailedError
from charles_core.domain.missoes import (
    EXIGE_PIN,
    LOOP_REPETICOES,
    Atividade,
    Coleira,
    EstadoMissao,
    EventoMissao,
    Missao,
    criaria_ciclo,
    dentro_do_horario,
    em_loop,
    fora_da_coleira,
    linha_do_tempo,
    montar_placar,
    montar_tarefa,
    problema,
    transicao,
    validar_coleira,
    validar_dados,
    validar_horario,
)
from charles_core.domain.uso import Orcamento
from charles_core.infrastructure.busca import SqliteBuscaRepository
from charles_core.infrastructure.db import Database
from charles_core.infrastructure.missoes import SqliteMissoesRepository

E, V = EstadoMissao, EventoMissao
T0 = datetime(2026, 11, 28, 14, 0, tzinfo=UTC)


def _missao(estado: EstadoMissao = E.EXECUTANDO, **dados: object) -> Missao:
    return Missao(1, validar_dados("Arrumar docs", "Revisar o README", **dados), estado, T0, T0)  # type: ignore[arg-type]


# ------------------------------------------------------------------ transições
def test_caminho_feliz_completo() -> None:
    e = E.BACKLOG
    for ev, esperado in [
        (V.PLANEJAR, E.PLANEJANDO),
        (V.PLANO_PRONTO, E.AGUARDANDO_PLANO),
        (V.REPLANEJAR, E.PLANEJANDO),
        (V.PLANO_PRONTO, E.AGUARDANDO_PLANO),
        (V.APROVAR_PLANO, E.EXECUTANDO),
        (V.TERMINOU, E.EM_REVISAO),
        (V.AJUSTAR, E.EXECUTANDO),
        (V.TERMINOU, E.EM_REVISAO),
        (V.ACEITAR, E.ENTREGUE),
    ]:
        e = transicao(e, ev)
        assert e is esperado


def test_nada_executa_sem_aprovar_o_plano() -> None:
    """MIS-02: o único caminho para 'executando' passa por aguardando_plano + aprovar (com PIN)."""
    chegam_em_execucao = set()
    for estado, evento in itertools.product(E, V):
        try:
            if transicao(estado, evento, antes_da_pausa=E.EXECUTANDO) is E.EXECUTANDO:
                chegam_em_execucao.add((estado, evento))
        except ValidationFailedError:
            pass
    assert chegam_em_execucao == {
        (E.AGUARDANDO_PLANO, V.APROVAR_PLANO),
        (E.EM_REVISAO, V.AJUSTAR),  # já passou pelo portão
        (E.PAUSADA, V.RETOMAR),  # volta para onde estava (que também já passou)
    }
    assert V.APROVAR_PLANO in EXIGE_PIN and V.REVERTER in EXIGE_PIN


def test_estados_finais_nao_mudam() -> None:
    for final, ev in itertools.product((E.ENTREGUE, E.CANCELADA), V):
        with pytest.raises(ValidationFailedError):
            transicao(final, ev)


def test_pausar_e_retomar_volta_ao_estado_anterior() -> None:
    assert transicao(E.EXECUTANDO, V.PAUSAR) is E.PAUSADA
    assert transicao(E.PAUSADA, V.RETOMAR, antes_da_pausa=E.EXECUTANDO) is E.EXECUTANDO
    assert transicao(E.PAUSADA, V.RETOMAR, antes_da_pausa=E.PLANEJANDO) is E.PLANEJANDO
    for ruim in (E.BACKLOG, E.AGUARDANDO_PLANO, E.EM_REVISAO):
        with pytest.raises(ValidationFailedError):
            transicao(ruim, V.PAUSAR)
    with pytest.raises(ValidationFailedError):
        transicao(E.PAUSADA, V.RETOMAR)  # sem saber de onde veio, não adivinha
    with pytest.raises(ValidationFailedError):
        transicao(E.PAUSADA, V.RETOMAR, antes_da_pausa=E.EM_REVISAO)


def test_reverter_so_com_branch_e_cancelar_sempre() -> None:
    with pytest.raises(ValidationFailedError):
        transicao(E.BACKLOG, V.REVERTER)
    assert transicao(E.EM_REVISAO, V.REVERTER) is E.CANCELADA
    assert transicao(E.BACKLOG, V.CANCELAR) is E.CANCELADA


# ------------------------------------------------------------------ validação
def test_validar_dados_limpa_e_limita() -> None:
    d = validar_dados(
        "  Missão\n com ghp_" + "a" * 36,
        "objetivo",
        ["  ok  ", "", "dois"],
        "alta",
        date(2026, 12, 1),
        Orcamento(50, 30),
    )
    assert "ghp_" + "a" * 36 not in d.titulo and "\n" not in d.titulo
    assert d.criterios == ("ok", "dois")
    for args in [("", "x"), ("x", "  "), ("x", "y", ["c"] * 21)]:
        with pytest.raises(ValidationFailedError):
            validar_dados(*args)  # type: ignore[arg-type]
    with pytest.raises(ValidationFailedError):
        validar_dados("x", "y", prioridade="urgente")
    with pytest.raises(ValidationFailedError):
        validar_dados("x", "y", orcamento=Orcamento(0, None))


def test_coleira_e_horario() -> None:
    c = validar_coleira(["docs/", "docs", " "], ["Read", "Edit"], "22:00-06:00")
    assert c == Coleira(("docs",), ("Read", "Edit"), (22 * 60, 6 * 60))
    for ruim in (["../x"], ["/etc"]):
        with pytest.raises(ValidationFailedError):
            validar_coleira(ruim)
    with pytest.raises(ValidationFailedError):
        validar_coleira([], ["rm -rf"])
    for h in ("8:00-9:00", "10:00-10:00", "25:00-01:00"):
        with pytest.raises(ValidationFailedError):
            validar_horario(h)
    assert validar_horario("") is None
    noite = (22 * 60, 6 * 60)
    assert dentro_do_horario(noite, T0.replace(hour=23))
    assert dentro_do_horario(noite, T0.replace(hour=5, minute=59))
    assert not dentro_do_horario(noite, T0.replace(hour=6))
    assert dentro_do_horario(None, T0)


def test_fora_da_coleira() -> None:
    c = Coleira(("docs",), ("Read", "Edit"), (8 * 60, 18 * 60))
    assert fora_da_coleira(c, Atividade(T0, "Read:docs/a.md", "Read", "docs/a.md")) is None
    assert fora_da_coleira(c, Atividade(T0, "Bash:ls", "Bash")) == "ferramenta Bash fora da coleira"
    assert "fora das pastas" in (fora_da_coleira(c, Atividade(T0, "Edit:docsx", "Edit", "docsx/a")) or "")
    noite = Atividade(T0.replace(hour=20), "Read:docs", "Read", "docs")
    assert fora_da_coleira(c, noite) == "fora do horário da coleira"


# ------------------------------------------------------------------ detector (MIS-06)
def test_loop_trava_e_estouro() -> None:
    m = _missao(orcamento=Orcamento(max_acoes=100, max_minutos=60))
    iguais = [Atividade(T0 + timedelta(seconds=i), "Bash:make test") for i in range(LOOP_REPETICOES)]
    assert em_loop(iguais) is not None
    assert em_loop(iguais[:-1]) is None
    assert "mesma ação" in (problema(m, iguais, T0 + timedelta(minutes=1), timedelta(minutes=1)) or "")

    variadas = [Atividade(T0 + timedelta(seconds=i), f"Read:{i}") for i in range(10)]
    assert problema(m, variadas, T0 + timedelta(minutes=1), timedelta(minutes=1)) is None
    assert "travado" in (problema(m, variadas, T0 + timedelta(minutes=16), timedelta(minutes=1)) or "")
    assert "60 min" in (problema(m, variadas, T0 + timedelta(minutes=1), timedelta(minutes=61)) or "")
    muitas = [Atividade(T0, f"Read:{i}") for i in range(100)]
    assert "100 ações" in (problema(m, muitas, T0, timedelta()) or "")
    # sem agente trabalhando, nada a detectar
    assert problema(_missao(E.EM_REVISAO), iguais, T0 + timedelta(hours=5), timedelta(hours=5)) is None


def test_placar_so_conta_o_que_aconteceu() -> None:
    t0 = datetime(2026, 11, 1, tzinfo=UTC)
    ev = [
        {"missao_id": 1, "tipo": "criada", "em": t0},
        {"missao_id": 1, "tipo": "ajustar", "em": t0 + timedelta(hours=1)},
        {"missao_id": 1, "tipo": "aceitar", "em": t0 + timedelta(hours=2)},
        {"missao_id": 2, "tipo": "criada", "em": t0},
        {"missao_id": 2, "tipo": "aceitar", "em": t0 + timedelta(hours=4)},
        {"missao_id": 3, "tipo": "aceitar", "em": t0 + timedelta(hours=9)},  # criada fora da janela: sem duração
        {"missao_id": 4, "tipo": "reverter", "em": t0},
        {"missao_id": 5, "tipo": "cancelar", "em": t0},
        {"missao_id": 6, "tipo": "pausa_automatica", "em": t0},
        {"missao_id": 6, "tipo": "replanejar", "em": t0},
    ]
    p = montar_placar(ev)
    assert (p.entregues, p.canceladas, p.revertidas, p.ajustes) == (3, 2, 1, 1)
    assert (p.replanejamentos, p.pausas_automaticas) == (1, 1)
    assert p.horas_ate_entregar == 3.0  # mediana de 2 h e 4 h
    assert montar_placar([]).horas_ate_entregar is None


def test_linha_do_tempo_so_com_transicoes_gravadas() -> None:
    inicio = datetime(2026, 11, 20, tzinfo=UTC)
    agora = inicio + timedelta(days=2)
    h = lambda n: inicio + timedelta(hours=n)  # noqa: E731
    d = validar_dados("Arrumar docs", "Revisar o README")
    # 1: criada dentro da janela e entregue; 2: criada antes, ainda executando;
    # 3: terminou antes da janela (fica de fora); 4: criada antes, nenhuma transição (estado atual).
    missoes = [
        Missao(1, d, E.ENTREGUE, h(1), h(10)),
        Missao(2, d, E.EXECUTANDO, inicio - timedelta(days=3), h(5)),
        Missao(3, d, E.ENTREGUE, inicio - timedelta(days=9), inicio - timedelta(days=8)),
        Missao(4, d, E.BACKLOG, inicio - timedelta(days=1), inicio - timedelta(days=1)),
    ]
    ev = [
        {"missao_id": 1, "em": h(1), "de": None, "para": "backlog"},
        {"missao_id": 1, "em": h(2), "de": "backlog", "para": "planejando"},
        {"missao_id": 1, "em": h(4), "de": "planejando", "para": "aguardando_plano"},
        {"missao_id": 1, "em": h(5), "de": "aguardando_plano", "para": "executando"},
        {"missao_id": 1, "em": h(10), "de": "em_revisao", "para": "entregue"},
        {"missao_id": 2, "em": h(5), "de": "aguardando_plano", "para": "executando"},
        # evento que não muda de estado: não parte a barra
        {"missao_id": 2, "em": h(5) + timedelta(minutes=3), "de": "executando", "para": "executando"},
        {"missao_id": 2, "em": h(6), "de": "executando", "para": "inventado"},  # ignorado
        {"missao_id": 9, "em": h(3), "de": "backlog", "para": "planejando"},  # missão que não existe
        {"missao_id": 2, "em": agora + timedelta(hours=1), "de": "executando", "para": "pausada"},  # futuro
    ]
    linhas = {linha.missao_id: linha for linha in linha_do_tempo(missoes, ev, inicio, agora)}
    assert set(linhas) == {1, 2, 4}
    t1 = [(t.estado, t.de, t.ate, t.aberto) for t in linhas[1].trechos]
    assert t1 == [
        (E.BACKLOG, h(1), h(2), False),
        (E.PLANEJANDO, h(2), h(4), False),
        (E.AGUARDANDO_PLANO, h(4), h(5), False),
        (E.EXECUTANDO, h(5), h(10), False),  # sem o em_revisao gravado, não inventa
    ]
    t2 = [(t.estado, t.de, t.ate, t.aberto) for t in linhas[2].trechos]
    assert t2 == [(E.AGUARDANDO_PLANO, inicio, h(5), False), (E.EXECUTANDO, h(5), agora, True)]
    assert [(t.estado, t.de, t.aberto) for t in linhas[4].trechos] == [(E.BACKLOG, inicio, True)]
    ordem = [linha.missao_id for linha in linha_do_tempo(missoes, ev, inicio, agora)]
    assert ordem == [2, 4, 1]  # pelo começo da barra
    assert len(linha_do_tempo(missoes, ev, inicio, agora, limite=1)) == 1


def test_ciclos_de_dependencia() -> None:
    arestas = [(1, 2), (2, 3)]
    assert criaria_ciclo(arestas, (3, 1))
    assert criaria_ciclo(arestas, (1, 1))
    assert not criaria_ciclo(arestas, (1, 3))
    assert not criaria_ciclo(arestas, (4, 1))


# ------------------------------------------------------------------ prompt (R11)
def test_tarefa_vem_de_modelo_fixo() -> None:
    m = _missao(E.PLANEJANDO, criterios=["testes verdes"])
    t = montar_tarefa(m, E.PLANEJANDO)
    assert t.startswith("Missão #1: Arrumar docs") and "PLANEJAMENTO" in t and "- testes verdes" in t
    t2 = montar_tarefa(m, E.EXECUTANDO, ["ler", "corrigir"])
    assert "1. ler\n2. corrigir" in t2 and "PLANEJAMENTO" not in t2


# ------------------------------------------------------------------ repositório
def test_repositorio_ida_e_volta_eventos_plano_relatorio(db: Database) -> None:
    repo = SqliteMissoesRepository(db)
    d = validar_dados(
        "Docs",
        "Revisar o README",
        ["ok"],
        "alta",
        date(2026, 12, 1),
        Orcamento(10, None),
        validar_coleira(["docs"], ["Read"], "08:00-18:00"),
    )
    m = repo.criar(d, "daniel", T0)
    assert m.estado is E.BACKLOG and m.dados == d and repo.obter(m.id) == m
    pausada = replace(m, estado=E.PAUSADA, antes_da_pausa=E.EXECUTANDO, motivo_pausa="loop", agente="missao-1")
    repo.salvar(pausada)
    assert repo.obter(m.id) == pausada and repo.por_agente("missao-1") == pausada
    assert [x.id for x in repo.listar(frozenset({E.PAUSADA}))] == [m.id]
    assert repo.listar(frozenset({E.BACKLOG})) == []

    repo.registrar_evento(m.id, T0, "transicao", "daniel", E.BACKLOG, E.PLANEJANDO)
    repo.registrar_evento(m.id, T0, "pausa", "charles", texto="loop")
    assert [e["tipo"] for e in repo.eventos(m.id)] == ["pausa", "transicao"]

    repo.salvar_plano(m.id, ["a", "b"])
    repo.salvar_plano(m.id, ["c"])
    assert repo.plano(m.id) == ["c"]
    repo.salvar_relatorio(m.id, T0, {"resumo": "ok"})
    assert repo.relatorio(m.id) == {"resumo": "ok", "em": T0}

    outra = repo.criar(validar_dados("B", "b"), "daniel", T0)
    repo.adicionar_dependencia(outra.id, m.id)
    repo.adicionar_dependencia(outra.id, m.id)
    assert repo.dependencias() == [(outra.id, m.id)]
    assert repo.remover_dependencia(outra.id, m.id) and not repo.remover_dependencia(outra.id, m.id)


def test_busca_acha_missoes(db: Database) -> None:
    """NUC-11: missões entram na busca universal pelos gatilhos da 017."""
    repo = SqliteMissoesRepository(db)
    m = repo.criar(validar_dados("Migrar backup", "Trocar o restic de servidor", ["restauração testada"]), "d", T0)
    r = BuscaService(SqliteBuscaRepository(db)).buscar("restic", painel=False)
    assert [(x.fonte, x.ref) for x in r] == [(Fonte.MISSAO, m.id)]
