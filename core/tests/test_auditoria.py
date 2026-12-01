"""V3, etapa 2h: consulta da auditoria (NUC-05)."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from core_helpers import ORIGIN, login

from charles_core.application.auditoria import AuditoriaService
from charles_core.domain.auditoria import LIMITE_MAX, filtro_auditoria
from charles_core.domain.errors import ValidationFailedError
from charles_core.infrastructure.db import Database
from charles_core.infrastructure.repositories import SqliteAuditLog

T0 = datetime(2026, 11, 20, 12, tzinfo=UTC)
H = {"Origin": ORIGIN}


def test_filtro_valida() -> None:
    f = filtro_auditoria(evento=" Agente ", texto="  pausou   x ", limite=10_000)
    assert f.evento == "agente" and f.texto == "pausou x" and f.limite == LIMITE_MAX
    for ruim in (
        {"evento": "agente%"},
        {"evento": "a b"},
        {"texto": "x" * 101},
        {"desde": datetime(2026, 1, 1)},  # sem fuso
        {"desde": T0, "ate": T0 - timedelta(days=1)},
        {"antes_de": 0},
    ):
        with pytest.raises(ValidationFailedError):
            filtro_auditoria(**ruim)


@pytest.fixture
def log(tmp_path: Path) -> SqliteAuditLog:
    db = Database(tmp_path / "charles.db")
    db.initialize()
    a = SqliteAuditLog(db)
    a.record("login_ok", T0, "192.168.0.10", "daniel")
    a.record("agentes_modo", T0 + timedelta(hours=1), None, "daniel: copiloto -> manual")
    a.record("agente_decisao", T0 + timedelta(hours=2), None, "daniel aprovou api: 100% pronto")
    a.record("agenteXdecisao", T0 + timedelta(hours=3), None, "não deve casar com o prefixo agente_")
    a.record("agente_limite", T0 + timedelta(hours=4), None, "web pausado: token=ghp_" + "a" * 36)
    return a


def _ids(svc: AuditoriaService, **kw: Any) -> list[str]:
    return [e.event for e in svc.consultar(filtro_auditoria(**kw))]


def test_consulta_filtra_e_escapa_curingas(log: SqliteAuditLog) -> None:
    svc = AuditoriaService(log)
    assert _ids(svc)[0] == "agente_limite"  # mais recente primeiro
    # "_" no prefixo é literal: agenteXdecisao fica de fora.
    assert _ids(svc, evento="agente_") == ["agente_limite", "agente_decisao"]
    assert _ids(svc, evento="agente") == ["agente_limite", "agenteXdecisao", "agente_decisao", "agentes_modo"]
    assert _ids(svc, texto="100%") == ["agente_decisao"]  # % é literal
    assert _ids(svc, texto="%") == ["agente_decisao"]
    assert _ids(svc, texto="192.168") == ["login_ok"]  # procura no IP também
    assert _ids(svc, texto="MANUAL") == ["agentes_modo"]
    assert _ids(svc, desde=T0 + timedelta(minutes=30), ate=T0 + timedelta(hours=2)) == [
        "agente_decisao",
        "agentes_modo",
    ]
    assert "agentes_modo" in svc.eventos() and svc.eventos() == sorted(svc.eventos())


def test_paginacao_por_id_e_segredo_escondido_na_saida(log: SqliteAuditLog) -> None:
    svc = AuditoriaService(log)
    p1 = svc.consultar(filtro_auditoria(limite=2))
    p2 = svc.consultar(filtro_auditoria(limite=2, antes_de=p1[-1].id))
    assert len(p1) == 2 and len(p2) == 2 and not {e.id for e in p1} & {e.id for e in p2}
    detalhe = p1[0].detail
    assert "ghp_" + "a" * 36 not in detalhe and "web pausado" in detalhe


def test_api_so_painel_desbloqueado(client: Any) -> None:
    assert client.get("/api/v1/auditoria").status_code == 401
    login(client)
    corpo = client.get("/api/v1/auditoria", params={"evento": "login", "limite": 1}).json()
    assert corpo["linhas"][0]["evento"].startswith("login")
    assert corpo["antes_de"] == corpo["linhas"][0]["id"]  # página cheia: pode haver mais
    assert "login_ok" in client.get("/api/v1/auditoria/eventos").json()["eventos"]
    assert client.get("/api/v1/auditoria", params={"evento": "x%"}).status_code == 422
    assert client.get("/api/v1/auditoria", params={"limite": 501}).status_code == 422

    # Token nenhum vê, nem com todos os escopos que um token pode ter.
    token, _ = client.container.auth.create_token(f"mcp-{secrets.token_hex(3)}", ["agentes:read", "status:read"], None)
    auth = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/auditoria", headers=auth).status_code == 403
    assert client.get("/api/v1/auditoria/eventos", headers=auth).status_code == 403

    assert client.post("/api/v1/auth/lock", headers=H).status_code == 200
    assert client.get("/api/v1/auditoria").status_code == 423
