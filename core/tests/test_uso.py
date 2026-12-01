"""V3, etapa 2f: uso por agente (NUC-14) e limite de agentes simultâneos (NUC-15)."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from core_helpers import login

from charles_core.application.agentes import AgentesService
from charles_core.application.barramento import Barramento
from charles_core.application.caixa_preta import CaixaPretaService
from charles_core.domain.agentes import Evento, Modo, TipoEvento
from charles_core.domain.uso import (
    EventoUso,
    Orcamento,
    acima_do_limite,
    estourou,
    sugerir_limite,
    uso_por_dia,
)
from charles_core.infrastructure.agentes import SqliteAgentesRepository
from charles_core.infrastructure.caixa_preta import SqliteCaixaPretaRepository
from charles_core.infrastructure.db import Database
from charles_core.infrastructure.sistema import ram_total_mb

T0 = datetime(2026, 11, 1, 12, tzinfo=UTC)


# ------------------------------------------------------------------ domínio puro
def test_uso_conta_acoes_e_tempo_ativo_sem_as_pausas_longas() -> None:
    m = timedelta(minutes=1)
    eventos = [
        EventoUso("api", T0, "acao"),
        EventoUso("api", T0 + 2 * m, "acao"),
        EventoUso("api", T0 + 3 * m, "permissao"),
        EventoUso("api", T0 + 60 * m, "acao"),  # voltou depois de 57 min: o intervalo não conta
        EventoUso("web", T0, "acao"),
        EventoUso("api", T0 + timedelta(days=1), "acao"),
    ]
    uso = uso_por_dia(eventos)
    assert [(u.agente, u.dia.day) for u in uso] == [("api", 2), ("web", 1), ("api", 1)]
    api = uso[2]
    assert api.acoes == 3 and api.permissoes == 1 and api.ativo == 3 * m and api.tokens is None


def test_orcamento_e_limite() -> None:
    assert estourou(10, timedelta(), Orcamento(max_acoes=10)) == "orçamento de 10 ações esgotado"
    assert estourou(9, timedelta(minutes=30), Orcamento(max_acoes=10, max_minutos=30)) is not None
    assert estourou(9, timedelta(minutes=29), Orcamento(max_acoes=10, max_minutos=30)) is None
    assert estourou(10**6, timedelta(days=9), Orcamento()) is None
    assert acima_do_limite(2, 2) and not acima_do_limite(1, 2)


def test_sugestao_de_limite_pela_ram() -> None:
    assert sugerir_limite(8192) == 8  # T110
    assert sugerir_limite(1024) == 1  # Pi de 1 GB: nunca menos de 1
    assert sugerir_limite(None) is None


def test_ram_total_le_meminfo(tmp_path: Path) -> None:
    f = tmp_path / "meminfo"
    f.write_text("MemTotal:        8048204 kB\nMemFree: 1 kB\n", encoding="ascii")
    assert ram_total_mb(f) == 7859
    assert ram_total_mb(tmp_path / "nao-existe") is None
    f.write_text("lixo\n", encoding="ascii")
    assert ram_total_mb(f) is None


# ------------------------------------------------------------------ serviço
class _Relogio:
    def __init__(self) -> None:
        self.agora = T0

    def now(self) -> datetime:
        return self.agora


def _ev(nome: str, tipo: TipoEvento = TipoEvento.INICIO, sessao: str = "s1") -> Evento:
    return Evento(agente=nome, sessao=sessao, tipo=tipo, ferramenta="Bash", resumo="Bash: ls")


def test_sessao_alem_do_limite_nasce_pausada(tmp_path: Path) -> None:
    db = Database(tmp_path / "charles.db")
    db.initialize()
    pausados: list[tuple[str, str]] = []
    agentes = AgentesService(SqliteAgentesRepository(db), _Relogio(), Barramento(), Modo.COPILOTO)
    agentes.ligar_limite(2, lambda n, m: pausados.append((n, m)))
    agentes.registrar(_ev("a"))
    agentes.registrar(_ev("b"))
    agentes.registrar(_ev("a", TipoEvento.ACAO))  # mesma sessão: não é sessão nova
    assert pausados == []
    agentes.registrar(_ev("c"))
    assert pausados == [("c", "limite de 2 agentes simultâneos")]
    assert any("limite" in x.texto for x in agentes.atividade(5, "c"))
    agentes.registrar(_ev("a", TipoEvento.FIM))
    agentes.registrar(_ev("d"))  # c, pausado, ainda ocupa vaga: o processo dele está vivo
    assert [p[0] for p in pausados] == ["c", "d"]
    agentes.registrar(_ev("c", TipoEvento.FIM))
    agentes.registrar(_ev("d", TipoEvento.FIM))
    agentes.registrar(_ev("e"))  # só b vivo: cabe
    assert [p[0] for p in pausados] == ["c", "d"]
    assert agentes.ativos() == 2


def test_uso_vem_da_caixa_preta(tmp_path: Path) -> None:
    db = Database(tmp_path / "charles.db")
    db.initialize()
    relogio = _Relogio()
    cp = CaixaPretaService(SqliteCaixaPretaRepository(db), relogio)
    cp.registrar("api", "acao", "Bash: ls")
    relogio.agora = T0 + timedelta(minutes=1)
    cp.registrar("api", "acao", "Bash: pwd")
    cp.registrar("api", "aviso", "não conta")
    [u] = cp.uso(7)
    assert u.acoes == 2 and u.ativo == timedelta(minutes=1)


# ------------------------------------------------------------------ API
def test_api_uso(client: Any) -> None:
    login(client)
    token, _ = client.container.auth.create_token(f"hook-{secrets.token_hex(3)}", ["agentes:report"], None)
    hook = {"Authorization": f"Bearer {token}"}
    ev = {"agente": "uso-t", "sessao": "s-1", "tipo": "acao", "ferramenta": "Bash", "resumo": "Bash: ls"}
    assert client.post("/api/v1/agentes/eventos", json=ev, headers=hook).status_code == 204
    corpo = client.get("/api/v1/agentes/uso").json()
    assert corpo["limite"] == 8 and corpo["ativos"] >= 1
    linha = next(d for d in corpo["dias"] if d["agente"] == "uso-t")
    assert linha["acoes"] == 1 and linha["tokens"] is None
    assert client.get("/api/v1/agentes/uso", headers=hook).status_code == 403
