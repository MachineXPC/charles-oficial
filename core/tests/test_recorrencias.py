"""V3, MIS-11: missões recorrentes. Cada vez só cria a missão no backlog (o portão do plano fica)."""

from __future__ import annotations

import asyncio
import secrets
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from core_helpers import ORIGIN, login

from charles_core import bootstrap
from charles_core.application.agenda import Agenda
from charles_core.application.recorrencias import RecorrenciasService
from charles_core.domain.agenda import ler_horario, proxima_ocorrencia
from charles_core.domain.missoes import TITULO_MAX, DadosMissao, EstadoMissao
from charles_core.domain.recorrencias import RECORRENCIAS_MAX, Recorrencia, dados_da_vez, pular, vez_chegou
from charles_core.infrastructure.agenda import SqliteAgendaEstado
from charles_core.infrastructure.db import Database

H = {"Origin": ORIGIN}
SP = ZoneInfo("America/Sao_Paulo")


def _sp(d: int, h: int, m: int = 0) -> datetime:
    return datetime(2026, 11, d, h, m, tzinfo=SP).astimezone(UTC)


def _rec(**kw: Any) -> Recorrencia:
    base: dict[str, Any] = {
        "id": 1,
        "modelo_id": 1,
        "horario": ler_horario("diario 08:00"),
        "ativa": True,
        "ultima_em": _sp(1, 15),
        "ultima_missao": None,
        "autor": "daniel",
        "criada_em": _sp(1, 15),
    }
    base.update(kw)
    return Recorrencia(**base)


# ------------------------------------------------------------------ domínio
def test_vez_chegou_so_depois_da_criacao_e_uma_vez() -> None:
    r = _rec()
    assert not vez_chegou(r, _sp(1, 16), SP)  # criada às 15h: a das 8h do dia não dispara
    assert vez_chegou(r, _sp(2, 8), SP)
    assert not vez_chegou(replace(r, ultima_em=_sp(2, 8)), _sp(2, 20), SP)
    assert not vez_chegou(replace(r, ativa=False), _sp(2, 8), SP)


def test_pular_enquanto_a_anterior_nao_terminou() -> None:
    assert not pular(None)
    assert not pular(EstadoMissao.ENTREGUE) and not pular(EstadoMissao.CANCELADA)
    for e in (EstadoMissao.BACKLOG, EstadoMissao.EXECUTANDO, EstadoMissao.PAUSADA, EstadoMissao.EM_REVISAO):
        assert pular(e)


def test_dados_da_vez_data_no_titulo_sem_prazo() -> None:
    from datetime import date

    d = DadosMissao("x" * TITULO_MAX, "objetivo", prazo=date(2026, 1, 1))
    n = dados_da_vez(d, _sp(5, 8), SP)
    assert n.titulo.endswith(" · 05/11") and len(n.titulo) <= TITULO_MAX
    assert n.prazo is None and n.objetivo == "objetivo"


# ------------------------------------------------------------------ serviço + API (demo)
def _modelo(client: Any) -> int:
    corpo = {
        "titulo": "Atualizar dependências",
        "objetivo": "Ver o que está velho",
        "repositorio": bootstrap.DEMO_REPOSITORIO,
    }
    r = client.post("/api/v1/missoes", json=corpo, headers=H)
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def test_cria_no_backlog_e_nao_acumula(client: Any) -> None:
    login(client)
    c = client.container
    mid = _modelo(client)
    r = client.post("/api/v1/missoes/recorrencias", json={"modelo_id": mid, "horario": "diario 08:00"}, headers=H)
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    s: RecorrenciasService = c.recorrencias
    base = datetime.fromisoformat(r.json()["ultima_em"])
    primeira = base + timedelta(days=1, hours=1)
    criadas = s.tick(primeira)
    assert len(criadas) == 1
    nova = c.missoes.obter(criadas[0])
    assert nova.estado is EstadoMissao.BACKLOG  # só cria: planejar e aprovar continuam do Daniel
    assert nova.dados.titulo.startswith("Atualizar dependências · ") and nova.agente is None
    assert s.tick(primeira + timedelta(minutes=1)) == []  # mesma vez: não repete
    # Dia seguinte: a anterior ainda está no backlog → pula.
    assert s.tick(primeira + timedelta(days=1)) == []
    # Cancelada a anterior, a próxima vez cria de novo.
    c.missoes.cancelar(criadas[0], "daniel")
    assert len(s.tick(primeira + timedelta(days=2))) == 1
    lista = client.get("/api/v1/missoes/recorrencias").json()["recorrencias"]
    minha = next(x for x in lista if x["id"] == rid)  # a demo traz outra, desligada
    assert minha["horario"] == "diario 08:00" and minha["ativa"] and minha["ultima_missao"] is not None
    eventos = c.missoes.eventos(criadas[0])
    assert eventos[-1]["por"] == f"recorrência #{rid}"


def test_desligar_religar_e_apagar(client: Any) -> None:
    login(client)
    s = client.container.recorrencias
    mid = _modelo(client)
    rid = client.post(
        "/api/v1/missoes/recorrencias", json={"modelo_id": mid, "horario": "semanal seg 09:00"}, headers=H
    ).json()["id"]
    assert client.put(f"/api/v1/missoes/recorrencias/{rid}", json={"ativa": False}, headers=H).status_code == 204
    longe = datetime.now(UTC) + timedelta(days=30)
    assert s.tick(longe) == []  # desligada não cria
    # Religar marca agora: as vezes perdidas enquanto desligada não disparam.
    assert client.put(f"/api/v1/missoes/recorrencias/{rid}", json={"ativa": True}, headers=H).status_code == 204
    assert s.tick(datetime.now(UTC) + timedelta(minutes=1)) == []
    assert client.delete(f"/api/v1/missoes/recorrencias/{rid}", headers=H).status_code == 204
    assert client.delete(f"/api/v1/missoes/recorrencias/{rid}", headers=H).status_code == 404


def test_validacao_e_limite(client: Any) -> None:
    login(client)
    mid = _modelo(client)
    for corpo in ({"modelo_id": mid, "horario": "0 8 * * *"}, {"modelo_id": 999999, "horario": "diario 08:00"}):
        assert client.post("/api/v1/missoes/recorrencias", json=corpo, headers=H).status_code in (404, 422)
    for _ in range(RECORRENCIAS_MAX):
        ok = client.post("/api/v1/missoes/recorrencias", json={"modelo_id": mid, "horario": "diario 07:00"}, headers=H)
        assert ok.status_code == 201
    demais = client.post("/api/v1/missoes/recorrencias", json={"modelo_id": mid, "horario": "diario 07:00"}, headers=H)
    assert demais.status_code == 422


def test_proxima_ocorrencia() -> None:
    d = ler_horario("diario 08:00")
    assert proxima_ocorrencia(d, _sp(2, 7), SP) == _sp(2, 8)
    assert proxima_ocorrencia(d, _sp(2, 8), SP) == _sp(3, 8)  # estritamente depois
    s = ler_horario("semanal seg 08:00")  # 2026-11-02 é segunda
    assert proxima_ocorrencia(s, _sp(4, 10), SP) == _sp(9, 8)


def test_agenda_lista_recorrencias_ligadas_em_ordem(client: Any) -> None:
    login(client)
    mid = _modelo(client)
    client.post("/api/v1/missoes/recorrencias", json={"modelo_id": mid, "horario": "diario 23:59"}, headers=H)
    itens = client.get("/api/v1/missoes/agenda").json()["itens"]
    minhas = [i for i in itens if i["missao"] == mid]
    assert len(minhas) == 1 and minhas[0]["nome"].endswith("Atualizar dependências")
    assert all(i["missao"] != 1 for i in itens)  # a da demo está desligada: não aparece
    assert [i["proxima"] for i in itens] == sorted(i["proxima"] for i in itens)


def test_placar_pela_api(client: Any) -> None:
    login(client)
    mid = _modelo(client)
    client.post(f"/api/v1/missoes/{mid}/cancelar", json={"confirmar": True}, headers=H)
    p = client.get("/api/v1/missoes/placar?dias=7").json()
    assert p["dias"] == 7 and p["canceladas"] >= 1 and p["entregues"] == 0 and p["horas_ate_entregar"] is None
    assert client.get("/api/v1/missoes/placar?dias=0").status_code == 422


def test_linha_do_tempo_pela_api(client: Any) -> None:
    login(client)
    mid = _modelo(client)
    client.post(f"/api/v1/missoes/{mid}/cancelar", json={"confirmar": True}, headers=H)
    r = client.get("/api/v1/missoes/linha-do-tempo?dias=3").json()
    assert r["inicio"] < r["agora"]
    minha = next((m for m in r["missoes"] if m["id"] == mid), None)
    # criada no backlog e cancelada: no máximo um trecho fechado (some se foi no mesmo instante)
    if minha is not None:
        assert [t["estado"] for t in minha["trechos"]] == ["backlog"]
        assert not minha["trechos"][0]["aberto"]
    assert all(t["de"] <= t["ate"] for m in r["missoes"] for t in m["trechos"])
    assert client.get("/api/v1/missoes/linha-do-tempo?dias=61").status_code == 422


def test_token_le_mas_nao_cria(client: Any) -> None:
    c = client.container
    login(client)
    mid = _modelo(client)
    token, _ = c.auth.create_token(f"mcp-{secrets.token_hex(3)}", ["missoes:read"], None)
    auth = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/missoes/recorrencias", headers=auth).status_code == 200
    r = client.post("/api/v1/missoes/recorrencias", json={"modelo_id": mid, "horario": "diario 08:00"}, headers=auth)
    assert r.status_code == 403


def test_agenda_chama_a_cada_volta(tmp_path: Path) -> None:
    db = Database(tmp_path / "charles.db")
    db.initialize()

    class _Relogio:
        def now(self) -> datetime:
            return _sp(2, 8)

    vistos: list[datetime] = []
    agenda = Agenda(SqliteAgendaEstado(db), _Relogio(), SP)
    assert agenda.vazia
    agenda.a_cada_volta("r", vistos.append)

    def quebra(_: datetime) -> None:
        raise RuntimeError("x")

    agenda.a_cada_volta("ruim", quebra)
    asyncio.run(agenda.tick())
    asyncio.run(agenda.tick())
    assert len(vistos) == 2 and not agenda.vazia


@pytest.mark.parametrize("horario", ["diario 08:00", "semanal dom 23:59"])
def test_horario_guardado_ida_e_volta(tmp_path: Path, horario: str) -> None:
    from charles_core.infrastructure.recorrencias import SqliteRecorrencias

    db = Database(tmp_path / "charles.db")
    db.initialize()
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO missoes (titulo, objetivo, autor, criada_em, atualizada_em) VALUES ('t', 'o', 'd', 'x', 'x')"
        )
    repo = SqliteRecorrencias(db)
    r = repo.criar(1, ler_horario(horario), "daniel", _sp(1, 9))
    assert str(repo.listar()[0].horario) == horario and r.ativa and r.ultima_missao is None
