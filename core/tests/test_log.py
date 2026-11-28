"""V3, etapa 4c: log ao vivo com filtros sobre a caixa-preta (OFI-07)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from core_helpers import login

from charles_core.application.caixa_preta import CaixaPretaService
from charles_core.domain.errors import ValidationFailedError
from charles_core.domain.log import filtro_log
from charles_core.infrastructure.caixa_preta import SqliteCaixaPretaRepository
from charles_core.infrastructure.db import Database

T0 = datetime(2026, 11, 28, 12, tzinfo=UTC)


class _Relogio:
    def __init__(self) -> None:
        self.agora = T0

    def now(self) -> datetime:
        self.agora += timedelta(seconds=1)
        return self.agora


def test_filtro_valida() -> None:
    f = filtro_log(agente="api", tipos=["acao", "acao", "aviso"], texto="  100%  feito ", limite=9999)
    assert f.tipos == ("acao", "aviso") and f.texto == "100% feito" and f.limite == 500
    for ruim in ({"tipos": ["DROP TABLE"]}, {"agente": "../x"}, {"texto": "x" * 101}, {"antes_de": 5, "depois_de": 1}):
        with pytest.raises(ValidationFailedError):
            filtro_log(**ruim)


def test_log_filtra_escapa_e_pagina(tmp_path: Path) -> None:
    db = Database(tmp_path / "c.db")
    db.initialize()
    cp = CaixaPretaService(SqliteCaixaPretaRepository(db), _Relogio())
    cp.registrar("api", "acao", "Bash: pytest -q")
    cp.registrar("api", "aviso", "100% pronto")
    cp.registrar("web", "acao", "Edit web/a.js")
    cp.registrar("api", "acao", "Read a_b.py")
    cp.registrar("api", "acao", "Read aXb.py")

    def textos(**kw: Any) -> list[str]:
        return [r.texto for r in cp.log(filtro_log(**kw))]

    assert textos(agente="api", tipos=["acao"]) == ["Read aXb.py", "Read a_b.py", "Bash: pytest -q"]
    assert textos(texto="%") == ["100% pronto"]  # literal
    assert textos(texto="a_b") == ["Read a_b.py"]  # "_" literal: aXb fica de fora
    todos = cp.log(filtro_log())
    assert textos(depois_de=todos[2].id) == ["Read aXb.py", "Read a_b.py"]  # só o que chegou depois
    assert textos(antes_de=todos[2].id, limite=1) == ["100% pronto"]


def test_api_log_na_demo(client: Any) -> None:
    login(client)
    r = client.get("/api/v1/log", params={"limite": 5}).json()
    assert 0 < len(r["linhas"]) <= 5 and r["ultimo"] == r["linhas"][0]["id"]
    novo = client.get("/api/v1/log", params={"depois_de": r["ultimo"]}).json()
    assert novo["linhas"] == [] and novo["ultimo"] == r["ultimo"]
    so_web = client.get("/api/v1/log", params={"agente": "web-hud"}).json()["linhas"]
    assert so_web and all(x["agente"] == "web-hud" for x in so_web)
    assert client.get("/api/v1/log", params={"tipo": "x;y"}).status_code == 422
