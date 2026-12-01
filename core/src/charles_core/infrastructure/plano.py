"""Plano do Daniel no SQLite (migração 010)."""

from __future__ import annotations

import json

from ..domain.agentes import EstadoPasso, OrigemPasso, Passo, PlanoDaniel
from .db import Database, from_db_required, to_db


class SqlitePlanoRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def plano(self, agente: str) -> PlanoDaniel | None:
        with self._db.connect() as conn:
            r = conn.execute("SELECT * FROM plano_daniel WHERE agente = ?", (agente,)).fetchone()
        if r is None:
            return None
        passos = tuple(
            Passo(str(p["texto"]), EstadoPasso(p.get("estado", "pendente")), OrigemPasso.DANIEL)
            for p in json.loads(r["passos"])
        )
        return PlanoDaniel(r["agente"], passos, r["por"], from_db_required(r["em"]))

    def salvar(self, p: PlanoDaniel) -> None:
        passos = json.dumps([{"texto": x.texto, "estado": x.estado.value} for x in p.passos], ensure_ascii=False)
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO plano_daniel (agente, passos, por, em) VALUES (?, ?, ?, ?)"
                " ON CONFLICT(agente) DO UPDATE SET passos = excluded.passos, por = excluded.por, em = excluded.em",
                (p.agente, passos, p.por[:40], to_db(p.em)),
            )

    def apagar(self, agente: str) -> bool:
        with self._db.transaction() as conn:
            return conn.execute("DELETE FROM plano_daniel WHERE agente = ?", (agente,)).rowcount > 0
