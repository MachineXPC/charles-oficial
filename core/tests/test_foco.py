"""V3, MIS-18: Modo Foco — silencia tudo, menos bloqueios e risco. Só muda avisos (nunca a política)."""

from __future__ import annotations

from datetime import UTC, datetime, time
from typing import Any

from core_helpers import ORIGIN, FakeClock, login
from test_notifications import CRIT, WARN, alert, make_service

from charles_core.domain.foco import PASSAM_NO_FOCO, TipoAviso, silenciado
from charles_core.domain.notify import DailyFacts
from charles_core.infrastructure.db import Database

H = {"Origin": ORIGIN}


def test_tabela_do_foco() -> None:
    for t in TipoAviso:
        assert not silenciado(t, False)  # fora do foco nada muda
    assert {t for t in TipoAviso if not silenciado(t, True)} == set(PASSAM_NO_FOCO)
    assert not silenciado(TipoAviso.PEDIDO, True)  # agente esperando você é bloqueio: sempre avisa
    assert silenciado(TipoAviso.RESUMO, True) and silenciado(TipoAviso.ALERTA, True)


async def test_no_foco_so_o_critico_toca_e_o_aviso_espera(db: Database) -> None:
    ligado = {"v": True}
    clock = FakeClock(datetime(2026, 11, 25, 12, 0, tzinfo=UTC))
    svc, tg, metrics = make_service(db, clock, foco=lambda: ligado["v"])
    metrics.alerts = [alert("Down", CRIT, "Sem internet"), alert("Temp", WARN, "Pi quente")]
    await svc.tick()
    assert len(tg.sent) == 1 and "Sem internet" in tg.sent[0] and "Pi quente" not in tg.sent[0]
    ligado["v"] = False
    clock.advance(seconds=30)
    await svc.tick()
    assert "Pi quente" in tg.sent[-1]  # saiu do foco com o alerta ainda ativo: chega agora


async def test_no_foco_o_resumo_do_dia_nao_vai(db: Database) -> None:
    async def facts(day: datetime) -> DailyFacts:
        return DailyFacts(day, "Nominal", (), 100.0, 0, 0, "em dia", 0, 0)

    clock = FakeClock(datetime(2026, 11, 25, 8, 1, tzinfo=UTC))
    svc, tg, _ = make_service(db, clock, daily_summary_at=time(8, 0), summary=facts, foco=lambda: True)
    await svc.tick()
    assert tg.sent == []


def test_preferencia_foco(client: Any) -> None:
    login(client)
    p = client.container.preferencias
    assert client.get("/api/v1/preferencias").json()["foco"] is False and not p.foco_ligado()
    assert client.put("/api/v1/preferencias/foco", json={"valor": "sim"}, headers=H).status_code == 422
    assert client.put("/api/v1/preferencias/foco", json={"valor": True}, headers=H).status_code == 200
    assert p.foco_ligado()
    client.put("/api/v1/preferencias/foco", json={"valor": False}, headers=H)
    assert not p.foco_ligado()
