"""Travas no SQLite (migração 016)."""

from __future__ import annotations

from ..domain.travas import Trava
from .db import Database, from_db_required, to_db


class SqliteTravas:
    def __init__(self, db: Database) -> None:
        self._db = db

    def listar(self, agente: str | None = None) -> list[Trava]:
        sql, args = "SELECT * FROM travas", tuple[str, ...]()
        if agente is not None:
            sql, args = sql + " WHERE agente = ?", (agente,)
        with self._db.connect() as conn:
            rows = conn.execute(sql + " ORDER BY agente, caminho", args).fetchall()
        return [Trava(r["agente"], r["caminho"], r["regra_id"], r["por"], from_db_required(r["em"])) for r in rows]

    def gravar(self, t: Trava) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO travas (agente, caminho, regra_id, por, em) VALUES (?, ?, ?, ?, ?)",
                (t.agente, t.caminho, t.regra_id, t.por[:40], to_db(t.em)),
            )

    def apagar(self, agente: str, caminho: str) -> Trava | None:
        atual = next((t for t in self.listar(agente) if t.caminho == caminho), None)
        if atual is not None:
            with self._db.transaction() as conn:
                conn.execute("DELETE FROM travas WHERE agente = ? AND caminho = ?", (agente, caminho))
        return atual
