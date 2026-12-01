"""V3, etapa 2g: agendador mínimo e resumo dos agentes (NUC-17, NUC-32)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from core_helpers import login, make_settings

from charles_core import bootstrap
from charles_core.application.agenda import Agenda
from charles_core.domain.agenda import Frequencia, deve_rodar, ler_horario, ultima_ocorrencia
from charles_core.domain.errors import ValidationFailedError
from charles_core.domain.relatorios import FatosAgentes, UsoAgente, texto_markdown, texto_resumo
from charles_core.infrastructure.agenda import SqliteAgendaEstado
from charles_core.infrastructure.db import Database

SP = ZoneInfo("America/Sao_Paulo")


def _sp(d: int, h: int, m: int = 0) -> datetime:
    return datetime(2026, 11, d, h, m, tzinfo=SP)  # 2026-11-02 é uma segunda-feira


# ------------------------------------------------------------------ domínio
def test_ler_horario() -> None:
    h = ler_horario("  Diario  08:30 ")
    assert h.frequencia is Frequencia.DIARIO and str(h) == "diario 08:30"
    assert str(ler_horario("semanal seg 07:00")) == "semanal seg 07:00"
    for ruim in ("diario 8:30", "diario 24:00", "semanal 07:00", "diario seg 07:00", "mensal 01 08:00", "0 8 * * *"):
        with pytest.raises(ValidationFailedError):
            ler_horario(ruim)


def test_ultima_ocorrencia_diaria_e_semanal() -> None:
    d = ler_horario("diario 08:00")
    assert ultima_ocorrencia(d, _sp(2, 9), SP) == _sp(2, 8)
    assert ultima_ocorrencia(d, _sp(2, 7), SP) == _sp(1, 8)
    s = ler_horario("semanal seg 08:00")
    assert ultima_ocorrencia(s, _sp(4, 10), SP) == _sp(2, 8)  # quarta → segunda passada
    assert ultima_ocorrencia(s, _sp(2, 7), SP) == _sp(2, 8) - timedelta(days=7)
    assert ultima_ocorrencia(s, _sp(2, 8), SP) == _sp(2, 8)


def test_deve_rodar_uma_vez_e_nao_acumula() -> None:
    d = ler_horario("diario 08:00")
    assert not deve_rodar(d, None, _sp(2, 9), SP)  # nunca rodou: espera a próxima
    assert deve_rodar(d, _sp(1, 9), _sp(2, 8, 1), SP)
    assert not deve_rodar(d, _sp(2, 8, 1), _sp(2, 23), SP)
    # Core desligado por 3 dias: roda uma vez ao voltar.
    assert deve_rodar(d, _sp(1, 9), _sp(5, 12), SP)
    assert not deve_rodar(d, _sp(5, 12), _sp(5, 12, 30), SP)


def _fatos(**kw: Any) -> FatosAgentes:
    base: dict[str, Any] = {
        "desde": datetime(2026, 11, 1, tzinfo=UTC),
        "ate": datetime(2026, 11, 2, tzinfo=UTC),
        "dias": 1,
        "pedidos": 4,
        "aprovadas_por_voce": 2,
        "negadas_por_voce": 1,
        "negadas_por_regra": 1,
        "aprovadas_pelo_modo": 0,
        "expiradas": 0,
        "esperando_agora": 1,
        "sugestoes_de_nota": 2,
        "uso": (UsoAgente("api", 30, 12.4),),
    }
    base.update(kw)
    return FatosAgentes(**base)


def test_texto_do_resumo_so_tem_contagens() -> None:
    t = texto_resumo(_fatos())
    assert "você aprovou 2, negou 1" in t and "suas regras negaram 1" in t
    assert "api: 30 ações, 12 min ativo" in t and "1 pedido(s) esperando" in t
    assert "Nenhum agente" in texto_resumo(_fatos(pedidos=0, uso=()))
    assert "| api | 30 | 12 | n/d |" in texto_markdown(_fatos())


# ------------------------------------------------------------------ serviço
class _Relogio:
    def __init__(self, agora: datetime) -> None:
        self.agora = agora

    def now(self) -> datetime:
        return self.agora


def test_agenda_marca_antes_e_sobrevive_a_reinicio(tmp_path: Path) -> None:
    db = Database(tmp_path / "charles.db")
    db.initialize()
    relogio = _Relogio(_sp(1, 9).astimezone(UTC))
    feitas: list[datetime] = []
    agenda = Agenda(SqliteAgendaEstado(db), relogio, SP)
    agenda.adicionar("t", ler_horario("diario 08:00"), feitas.append)
    assert asyncio.run(agenda.tick()) == []  # primeira vez: só marca
    relogio.agora = _sp(2, 8, 0).astimezone(UTC)
    assert asyncio.run(agenda.tick()) == ["t"]
    assert asyncio.run(agenda.tick()) == []
    # "Reinício": outra Agenda, mesmo banco, mesmo dia → não repete.
    outra = Agenda(SqliteAgendaEstado(db), relogio, SP)
    outra.adicionar("t", ler_horario("diario 08:00"), feitas.append)
    assert asyncio.run(outra.tick()) == []

    def quebra(_agora: datetime) -> None:
        raise RuntimeError("falhou")

    outra.adicionar("ruim", ler_horario("diario 08:00"), quebra)
    asyncio.run(outra.tick())  # marca
    relogio.agora = _sp(3, 8, 0).astimezone(UTC)
    assert asyncio.run(outra.tick()) == ["t"]  # a que falhou não derruba as outras
    assert asyncio.run(outra.tick()) == []  # e não repete a cada tick
    assert len(feitas) == 2


def test_resumo_so_liga_com_telegram_e_horario(tmp_path: Path) -> None:
    sem = bootstrap.build_container(make_settings(tmp_path / "a"))
    assert sem.agenda is not None and sem.agenda.tarefas() == []
    # O laço roda mesmo sem resumo: as recorrências de missão (MIS-11) são criadas com o Core no ar.
    assert any(nome == "charles-agenda" for nome, _ in sem.background_jobs)
    segredos = tmp_path / "b" / "credentials"
    segredos.mkdir(parents=True)
    (segredos / "telegram-bot-token").write_text("123456:" + "x" * 35 + "\n", encoding="utf-8")  # falso
    com = bootstrap.build_container(
        make_settings(
            tmp_path / "b",
            telegram={"chat_id": 1, "resumo_agentes": "diario 08:00", "resumo_agentes_semanal": "semanal seg 08:00"},
        )
    )
    assert com.agenda is not None and [t.nome for t in com.agenda.tarefas()] == [
        "resumo-agentes",
        "resumo-agentes-semanal",
    ]
    assert any(nome == "charles-agenda" for nome, _ in com.background_jobs)
    with pytest.raises(ValueError, match="Horário inválido"):
        make_settings(tmp_path / "c", telegram={"chat_id": 1, "resumo_agentes": "todo dia"})


# ------------------------------------------------------------------ API
def test_api_relatorio_json_e_markdown(client: Any) -> None:
    login(client)
    corpo = client.get("/api/v1/relatorios/agentes?dias=7").json()
    assert corpo["dias"] == 7 and corpo["esperando_agora"] >= 1  # a demo tem pedidos esperando
    assert corpo["sugestoes_de_nota"] == 1 and "Detalhes só no painel" in corpo["texto"]
    md = client.get("/api/v1/relatorios/agentes.md")
    assert md.status_code == 200 and md.text.startswith("# Resumo dos agentes")
