"""Migração 004 (desafios do 2FA) sobre um banco que já existia: só acrescenta, nada se perde."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from charles_core.infrastructure.db import Database, to_db


def test_004_on_existing_database_keeps_data(tmp_path: Path) -> None:
    path = tmp_path / "charles.db"
    db = Database(path)
    db.initialize()
    now = to_db(datetime(2026, 1, 1, tzinfo=UTC))
    with sqlite3.connect(path) as conn:
        # Simula um banco de antes desta versão: sem a tabela nova, com dados de verdade.
        conn.execute("DROP TABLE totp_challenges")
        conn.execute("DELETE FROM schema_migrations WHERE version = '004_totp_challenges.sql'")
        conn.execute(
            "INSERT INTO users (username, password_hash, totp_secret, totp_last_counter, created_at)"
            " VALUES ('daniel', 'hash', 'SEGREDO', 42, ?)",
            (now,),
        )
        conn.execute(
            "INSERT INTO tasks (title, notes, column_name, priority, position, created_at, updated_at)"
            " VALUES ('Tarefa antiga', '', 'doing', 'normal', 1, ?, ?)",
            (now, now),
        )
    Database(path).initialize()  # aplica só o que falta
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT username, totp_secret, totp_last_counter FROM users").fetchall() == [
            ("daniel", "SEGREDO", 42)
        ]
        assert conn.execute("SELECT title, column_name FROM tasks").fetchall() == [("Tarefa antiga", "doing")]
        assert conn.execute("SELECT count(*) FROM totp_challenges").fetchone() == (0,)
        versions = [r[0] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
    assert "004_totp_challenges.sql" in versions and versions == sorted(versions)
    pasta = Path(__file__).resolve().parents[1] / "src" / "charles_core" / "infrastructure" / "migrations"
    assert versions == sorted(p.name for p in pasta.glob("*.sql"))  # todas aplicadas, em ordem
    assert versions[4:9] == [
        "005_agentes.sql",
        "006_workspace.sql",
        "007_decisoes_pelo_painel.sql",
        "008_risco_leitura.sql",
        "009_v3_controle.sql",
    ]
    Database(path).initialize()  # rodar de novo não muda nada


def test_009_sobre_banco_v2_preserva_agentes_e_decisoes(tmp_path: Path) -> None:
    """Banco da V2 (até a 008) com agentes e decisões: a 009 só acrescenta o controle."""
    path = tmp_path / "charles.db"
    Database(path).initialize()
    now = to_db(datetime(2026, 11, 1, tzinfo=UTC))
    with sqlite3.connect(path) as conn:
        sql_gatilhos = "SELECT name FROM sqlite_master WHERE type = 'trigger' AND name LIKE 'busca_%'"
        for gatilho in [r[0] for r in conn.execute(sql_gatilhos)]:
            conn.execute(f"DROP TRIGGER {gatilho}")
        v3 = (
            "recorrencias",
            "agente_controle",
            "controle_geral",
            "preferencias",
            "plano_daniel",
            "caixa_preta",
            "busca",
            "notas",
            "regras_ensinadas",
            "passo_a_passo",
            "travas",
            "missao_plano",
            "missao_eventos",
            "missao_relatorios",
            "missao_dependencias",
            "missoes",
            # Multiagente (Fase 2)
            "multiagente_planos",
            "multiagente_tarefas",
            "multiagente_execucoes",
            "multiagente_revisoes",
            "multiagente_historico",
            "multiagente_limites",
            # Novas tabelas de autorregeneração e NEXO
            "incidentes",
            "diagnosticos",
            "reproducoes",
            "correcoes_candidatas",
            "resultados_testes",
            "revisoes",
            "aprovacoes",
            "aplicacoes",
            "verificacoes",
            "recuperacoes",
            "alternativas",
            "hypotheses",
            "tasks",
            "experimentos",
            "evidencias",
            "retrospect_points",
            "capsulas",
            "referencias_artefatos",
            "referencias_externas",
            "decisoes_nexo",
        )
        for tabela in v3:
            conn.execute(f"DROP TABLE IF EXISTS {tabela}")
        conn.execute("DROP INDEX decisoes_ferramenta")
        conn.execute("DELETE FROM schema_migrations WHERE version >= '009'")
        conn.execute(
            "INSERT INTO agentes (nome, estado, sessao, plano, iniciado_em, atualizado_em)"
            " VALUES ('api', 'trabalhando', 's1', '[]', ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO decisoes (agente, chave, tipo, resumo, risco, status, criada_em)"
            " VALUES ('api', ?, 'permissao', 'Bash: ls', 'leitura', 'pendente', ?)",
            ("a" * 32, now),
        )
    Database(path).initialize()
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT nome, estado FROM agentes").fetchall() == [("api", "trabalhando")]
        assert conn.execute("SELECT risco, status FROM decisoes").fetchall() == [("leitura", "pendente")]
        assert conn.execute("SELECT pausa_geral, panico FROM controle_geral").fetchall() == [(0, 0)]
        assert conn.execute("SELECT count(*) FROM agente_controle").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM preferencias").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM plano_daniel").fetchone() == (0,)
        assert conn.execute("SELECT plano FROM agentes").fetchall() == [("[]",)]
        assert conn.execute("SELECT count(*) FROM missoes").fetchone() == (0,)  # 017
        # A 012 indexou a decisão que já existia (busca universal).
        assert conn.execute("SELECT fonte, titulo FROM busca").fetchall() == [("decisao", "Bash: ls")]
