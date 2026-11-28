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
    assert versions[-4:] == [
        "005_agentes.sql",
        "006_workspace.sql",
        "007_decisoes_pelo_painel.sql",
        "008_risco_leitura.sql",
    ]
    Database(path).initialize()  # rodar de novo não muda nada
