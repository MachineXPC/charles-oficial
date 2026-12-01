"""Passo a passo no SQLite (migração 015)."""

from __future__ import annotations

from datetime import datetime

from .db import Database, to_db


class SqlitePassoAPasso:
    def __init__(self, db: Database) -> None:
        self._db = db

    def ativos(self) -> set[str]:
        with self._db.connect() as conn:
            return {r["agente"] for r in conn.execute("SELECT agente FROM passo_a_passo")}

    def ligar(self, agente: str, por: str, em: datetime) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO passo_a_passo (agente, por, desde) VALUES (?, ?, ?) ON CONFLICT(agente) DO NOTHING",
                (agente, por[:40], to_db(em)),
            )

    def desligar(self, agente: str) -> bool:
        with self._db.transaction() as conn:
            return conn.execute("DELETE FROM passo_a_passo WHERE agente = ?", (agente,)).rowcount > 0
