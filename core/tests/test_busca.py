"""V3, etapa 2c: busca universal FTS5 (NUC-11)."""

from __future__ import annotations

import secrets
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from core_helpers import ORIGIN, login

from charles_core.application.busca import BuscaService
from charles_core.domain.busca import FIM, INICIO, Fonte, Trecho, montar_consulta, separar_trechos
from charles_core.domain.errors import ValidationFailedError
from charles_core.infrastructure.busca import SqliteBuscaRepository
from charles_core.infrastructure.db import Database, comandos_sql

H = {"Origin": ORIGIN}
EM = "2026-11-01T12:00:00+00:00"


def _gatilhos_busca(conn: sqlite3.Connection) -> list[str]:
    sql = "SELECT name FROM sqlite_master WHERE type = 'trigger' AND name LIKE 'busca_%'"
    return [r[0] for r in conn.execute(sql)]


# ------------------------------------------------------------------ domínio puro
def test_consulta_vira_termos_entre_aspas_com_prefixo() -> None:
    assert montar_consulta("Pausar  api") == '"pausar"* "api"*'
    assert montar_consulta("rm rm RM") == '"rm"*'


@pytest.mark.parametrize(
    "malicioso",
    ['" OR 1', 'a" NEAR(b', "titulo:segredo", "x* OR y", "(((", "NOT a", "a AND b"],
)
def test_sintaxe_do_fts5_nunca_passa(malicioso: str) -> None:
    consulta = montar_consulta(malicioso) if any(c.isalnum() for c in malicioso) else None
    if consulta is None:
        with pytest.raises(ValidationFailedError):
            montar_consulta(malicioso)
        return
    termos = consulta.split(" ")
    assert all(t.startswith('"') and t.endswith('"*') and t.count('"') == 2 for t in termos)


def test_consulta_vazia_ou_so_simbolos_e_erro() -> None:
    for texto in ("", "   ", "!!! ---"):
        with pytest.raises(ValidationFailedError):
            montar_consulta(texto)


def test_consulta_tem_limite_de_termos() -> None:
    assert montar_consulta(" ".join(f"p{i}" for i in range(30))).count('"*') == 8


def test_separar_trechos() -> None:
    marcado = f"…o agente {INICIO}pausou{FIM} a {INICIO}api{FIM}"
    assert separar_trechos(marcado) == (
        Trecho("…o agente ", False),
        Trecho("pausou", True),
        Trecho(" a ", False),
        Trecho("api", True),
    )
    assert separar_trechos("") == ()


def test_comandos_sql_nao_corta_gatilho() -> None:
    script = """-- comentário; com ponto e vírgula
CREATE TABLE a (x);
CREATE TRIGGER t AFTER INSERT ON a BEGIN
    INSERT INTO a VALUES (1);
    DELETE FROM a WHERE x = 2;
END;
CREATE INDEX i ON a (x)
"""
    cmds = comandos_sql(script)
    assert len(cmds) == 3
    assert cmds[1].startswith("CREATE TRIGGER") and cmds[1].rstrip(";").endswith("END")


# ------------------------------------------------------------------ SQLite (gatilhos + FTS5)
def _banco(tmp_path: Path) -> tuple[BuscaService, Path]:
    caminho = tmp_path / "charles.db"
    db = Database(caminho)
    db.initialize()
    return BuscaService(SqliteBuscaRepository(db)), caminho


def _decisao(conn: sqlite3.Connection, resumo: str, detalhe: str = "", agente: str = "api") -> int:
    cur = conn.execute(
        "INSERT INTO decisoes (agente, chave, tipo, ferramenta, resumo, detalhe, risco, status, criada_em)"
        " VALUES (?, ?, 'permissao', 'Bash', ?, ?, 'normal', 'pendente', ?)",
        (agente, secrets.token_hex(8), resumo, detalhe, EM),
    )
    return int(cur.lastrowid or 0)


def test_gatilhos_indexam_atualizam_e_apagam(tmp_path: Path) -> None:
    busca, caminho = _banco(tmp_path)
    with sqlite3.connect(caminho) as conn:
        did = _decisao(conn, "Rodar migração do banco", "alembic upgrade head")
        conn.execute(
            "INSERT INTO agentes_mensagens (agente, texto, autor, criada_em)"
            " VALUES ('web', 'revise o login', 'daniel', ?)",
            (EM,),
        )
        conn.execute(
            "INSERT INTO caixa_preta (em, agente, tipo, texto, hash_anterior, hash)"
            " VALUES (?, 'api', 'acao', 'pytest -q', ?, ?)",
            (EM, "0" * 64, "1" * 64),
        )
    # Sem acento acha com acento (remove_diacritics), e prefixo funciona.
    r = busca.buscar("migracao", painel=True)
    assert [(x.fonte, x.ref) for x in r] == [(Fonte.DECISAO, did)]
    assert any(t.destaque and t.texto.lower().startswith("migra") for t in r[0].trechos)
    assert busca.buscar("revis", painel=True)[0].fonte is Fonte.MENSAGEM
    assert busca.buscar("pytest", painel=True)[0].fonte is Fonte.CAIXA_PRETA
    with sqlite3.connect(caminho) as conn:
        conn.execute("UPDATE decisoes SET resposta = 'use o script novo', status = 'negada' WHERE id = ?", (did,))
    assert busca.buscar("script novo", painel=True)[0].ref == did
    with sqlite3.connect(caminho) as conn:
        conn.execute("DELETE FROM caixa_preta")
        conn.execute("DELETE FROM decisoes")
    assert busca.buscar("pytest", painel=True) == []
    assert busca.buscar("migracao", painel=True) == []


def test_filtros_de_fonte_e_agente_e_auditoria_so_no_painel(tmp_path: Path) -> None:
    busca, caminho = _banco(tmp_path)
    with sqlite3.connect(caminho) as conn:
        _decisao(conn, "deploy do site", agente="api")
        _decisao(conn, "deploy do banco", agente="web")
        conn.execute(
            "INSERT INTO audit_log (at, event, ip, detail) VALUES (?, 'modo_trocado', '10.0.0.1', 'deploy')", (EM,)
        )
    assert len(busca.buscar("deploy", painel=True)) == 3
    assert {r.fonte for r in busca.buscar("deploy", painel=False)} == {Fonte.DECISAO}
    # Pedir a auditoria explicitamente com um token também não adianta.
    assert busca.buscar("deploy", painel=False, fontes=frozenset({Fonte.AUDITORIA})) == []
    assert [r.agente for r in busca.buscar("deploy", painel=True, agente="web")] == ["web"]
    assert busca.buscar("deploy", painel=True, fontes=frozenset({Fonte.AUDITORIA}))[0].titulo == "modo_trocado"


def test_saida_esconde_segredo_gravado_antes_da_regra(tmp_path: Path) -> None:
    """Gravado cru direto no banco (simula regra de segredo nova): a busca esconde na saída."""
    busca, caminho = _banco(tmp_path)
    with sqlite3.connect(caminho) as conn:
        _decisao(conn, "exportar chave", "export TOKEN=sk-ant-abcdefghijklmnopqrstuvwxyz0123")
    r = busca.buscar("exportar", painel=True)
    texto = r[0].titulo + "".join(t.texto for t in r[0].trechos)
    assert "sk-ant-abcdefghijklmnopqrstuvwxyz0123" not in texto


def test_012_indexa_o_que_ja_existia(tmp_path: Path) -> None:
    """Banco que já tinha dados antes da 012: tudo entra no índice ao migrar."""
    caminho = tmp_path / "charles.db"
    Database(caminho).initialize()
    with sqlite3.connect(caminho) as conn:
        conn.execute("DROP TABLE busca")
        for gatilho in _gatilhos_busca(conn):
            conn.execute(f"DROP TRIGGER {gatilho}")
        conn.execute("DELETE FROM schema_migrations WHERE version = '012_busca.sql'")
        _decisao(conn, "antiga decisão do v2")
    db = Database(caminho)
    db.initialize()
    assert BuscaService(SqliteBuscaRepository(db)).buscar("antiga", painel=True)[0].fonte is Fonte.DECISAO


# ------------------------------------------------------------------ API
def test_api_busca_mensagem_e_auditoria_e_token_nao_ve_auditoria(client: Any) -> None:
    login(client)
    hook_token, _ = client.container.auth.create_token(f"hook-{secrets.token_hex(3)}", ["agentes:report"], None)
    evento = {"agente": "busca-t", "sessao": "s-1", "tipo": "inicio"}
    hook = {"Authorization": f"Bearer {hook_token}"}
    assert client.post("/api/v1/agentes/eventos", json=evento, headers=hook).status_code == 204
    marca = f"zebra{secrets.token_hex(3)}"
    r = client.post("/api/v1/agentes/mensagens", json={"agente": "busca-t", "texto": f"olhe a {marca}"}, headers=H)
    assert r.status_code == 201
    achados = client.get("/api/v1/busca", params={"q": marca}).json()["resultados"]
    assert achados and achados[0]["fonte"] == "mensagem" and achados[0]["agente"] == "busca-t"
    assert any(t["destaque"] for t in achados[0]["trechos"])
    assert client.get("/api/v1/busca", params={"q": "login_ok", "fonte": "auditoria"}).json()["resultados"]

    token, _ = client.container.auth.create_token(f"mcp-{secrets.token_hex(3)}", ["agentes:read"], None)
    ler = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/busca", params={"q": marca}, headers=ler).json()["resultados"]
    assert client.get("/api/v1/busca", params={"q": "login_ok"}, headers=ler).json()["resultados"] == []

    assert client.get("/api/v1/busca", params={"q": "!!!"}).status_code in (400, 422)
    assert client.get("/api/v1/busca", params={"q": "x", "fonte": "senhas"}).status_code == 422
