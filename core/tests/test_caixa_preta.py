"""V3, etapa 2: caixa-preta encadeada por hash (NUC-09)."""

from __future__ import annotations

import json
import secrets
import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from core_helpers import ORIGIN, login

from charles_core.application.caixa_preta import CaixaPretaService
from charles_core.domain.caixa_preta import GENESE, Registro, calcular_hash, verificar
from charles_core.infrastructure.caixa_preta import SqliteCaixaPretaRepository
from charles_core.infrastructure.db import Database

H = {"Origin": ORIGIN}
T0 = datetime(2026, 11, 1, 12, tzinfo=UTC)


def _cadeia(n: int) -> list[Registro]:
    regs: list[Registro] = []
    anterior = GENESE
    for i in range(n):
        em = T0 + timedelta(minutes=i)
        h = calcular_hash(anterior, em, "api", "acao", f"passo {i}")
        regs.append(Registro(i + 1, em, "api", "acao", f"passo {i}", anterior, h))
        anterior = h
    return regs


# ------------------------------------------------------------------ domínio puro
def test_cadeia_integra_confere() -> None:
    v = verificar(_cadeia(5))
    assert v.ok and v.conferidos == 5 and v.quebra_em is None


def test_alterar_texto_quebra_a_cadeia_no_registro_certo() -> None:
    regs = _cadeia(5)
    regs[2] = replace(regs[2], texto="nada aconteceu")
    v = verificar(regs)
    assert not v.ok and v.quebra_em == 3 and "alterado" in (v.motivo or "")


def test_apagar_do_meio_quebra_e_poda_do_comeco_nao() -> None:
    regs = _cadeia(5)
    assert verificar(regs[:2] + regs[3:]).quebra_em == 4
    assert verificar(regs[2:]).ok  # a retenção tira os mais antigos: a cadeia continua válida


def test_hash_nao_depende_do_fuso() -> None:
    from zoneinfo import ZoneInfo

    local = T0.astimezone(ZoneInfo("America/Sao_Paulo"))
    assert calcular_hash(GENESE, T0, "a", "t", "x") == calcular_hash(GENESE, local, "a", "t", "x")


# ------------------------------------------------------------------ SQLite + serviço
class _Relogio:
    def __init__(self) -> None:
        self.agora = T0

    def now(self) -> datetime:
        return self.agora


def _servico(tmp_path: Path, linhas: int = 50_000) -> tuple[CaixaPretaService, _Relogio, Path]:
    caminho = tmp_path / "charles.db"
    db = Database(caminho)
    db.initialize()
    relogio = _Relogio()
    return CaixaPretaService(SqliteCaixaPretaRepository(db), relogio, dias=30, linhas=linhas), relogio, caminho


def test_grava_encadeado_esconde_segredo_e_detecta_adulteracao_no_banco(tmp_path: Path) -> None:
    cp, _, caminho = _servico(tmp_path)
    cp.registrar("api", "acao", "Bash: ls")
    cp.registrar("api", "acao", "export TOKEN=sk-ant-abcdefghijklmnopqrstuvwxyz0123")
    cp.registrar("charles", "aviso", "daniel pausou api")
    assert cp.verificar().ok
    assert "sk-ant-abcdefghijklmnopqrstuvwxyz0123" not in cp.exportar()  # R4
    linhas = [json.loads(x) for x in cp.exportar().splitlines()]
    assert [x["hash_anterior"] for x in linhas[1:]] == [x["hash"] for x in linhas[:-1]]
    with sqlite3.connect(caminho) as conn:
        conn.execute("UPDATE caixa_preta SET texto = 'ls -la' WHERE id = 1")
    v = cp.verificar()
    assert not v.ok and v.quebra_em == 1


def test_retencao_por_dias_e_por_linhas(tmp_path: Path) -> None:
    cp, relogio, _ = _servico(tmp_path, linhas=1000)
    cp.registrar("api", "acao", "velho")
    relogio.agora = T0 + timedelta(days=31)
    for i in range(1005):
        cp.registrar("api", "acao", f"novo {i}")
    cp.podar()
    regs = cp.listar(2000)
    assert len(regs) == 1000 and all(r.texto != "velho" for r in regs)
    assert cp.verificar().ok


# ------------------------------------------------------------------ API
def test_api_le_confere_e_exporta_e_atividade_entra_na_caixa(client: Any) -> None:
    login(client)
    token, _ = client.container.auth.create_token(f"hook-{secrets.token_hex(3)}", ["agentes:report"], None)
    hook = {"Authorization": f"Bearer {token}"}
    evento = {"agente": "cx-teste", "sessao": "s-1", "tipo": "inicio"}
    assert client.post("/api/v1/agentes/eventos", json=evento, headers=hook).status_code == 204
    regs = client.get("/api/v1/caixa-preta?agente=cx-teste").json()["registros"]
    assert regs and regs[0]["agente"] == "cx-teste"
    assert client.get("/api/v1/caixa-preta/verificar").json()["ok"] is True
    exp = client.get("/api/v1/caixa-preta/exportar")
    assert exp.status_code == 200 and "attachment" in exp.headers["content-disposition"]
    # O hook (token de relato) não lê a caixa-preta; não existe rota de escrita.
    assert client.get("/api/v1/caixa-preta", headers=hook).status_code == 403
    assert client.post("/api/v1/caixa-preta", json={}, headers=H).status_code == 405
