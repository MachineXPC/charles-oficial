"""Estado do agendador: a última execução de cada tarefa, na tabela de chave/valor `agentes_config`
(migração 007). Chave "agenda:<nome>" (até 40 caracteres), valor ISO em UTC."""

from __future__ import annotations

from datetime import datetime

from .db import Database, from_db, to_db

PREFIXO = "agenda:"


class SqliteAgendaEstado:
    def __init__(self, db: Database) -> None:
        self._db = db

    def ultima(self, nome: str) -> datetime | None:
        with self._db.connect() as conn:
            r = conn.execute("SELECT valor FROM agentes_config WHERE chave = ?", (PREFIXO + nome,)).fetchone()
        return from_db(r["valor"]) if r else None

    def marcar(self, nome: str, em: datetime) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO agentes_config (chave, valor) VALUES (?, ?)"
                " ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor",
                (PREFIXO + nome, to_db(em)),
            )
