"""PARAR/pânico e preferências no SQLite (migração 009)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from ..domain.controle import Comando, ControleAgente, EstadoGeral
from .db import Database, from_db, from_db_required, to_db


def _controle(r: sqlite3.Row) -> ControleAgente:
    return ControleAgente(
        agente=r["agente"],
        comando=Comando(r["comando"]),
        motivo=r["motivo"],
        por=r["por"],
        em=from_db_required(r["em"]),
    )


class SqliteControleRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def controle(self, agente: str) -> ControleAgente | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM agente_controle WHERE agente = ?", (agente,)).fetchone()
        return _controle(row) if row else None

    def controles(self) -> list[ControleAgente]:
        with self._db.connect() as conn:
            rows = conn.execute("SELECT * FROM agente_controle ORDER BY agente").fetchall()
        return [_controle(r) for r in rows]

    def mandar(self, c: ControleAgente) -> None:
        if c.comando is Comando.SEGUIR:
            self.liberar(c.agente)
            return
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO agente_controle (agente, comando, motivo, por, em) VALUES (?, ?, ?, ?, ?)"
                " ON CONFLICT(agente) DO UPDATE SET comando = excluded.comando, motivo = excluded.motivo,"
                " por = excluded.por, em = excluded.em",
                (c.agente, c.comando.value, c.motivo, c.por[:40], to_db(c.em)),
            )

    def liberar(self, agente: str) -> bool:
        with self._db.transaction() as conn:
            return conn.execute("DELETE FROM agente_controle WHERE agente = ?", (agente,)).rowcount > 0

    def liberar_pausados(self) -> int:
        """Retomar todos: tira as pausas, mas mantém os pedidos de encerrar."""
        with self._db.transaction() as conn:
            return conn.execute("DELETE FROM agente_controle WHERE comando = 'pausar'").rowcount

    def geral(self) -> EstadoGeral:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM controle_geral WHERE id = 1").fetchone()
        if row is None:  # pragma: no cover - a migração cria a linha
            return EstadoGeral()
        return EstadoGeral(bool(row["pausa_geral"]), bool(row["panico"]), from_db(row["desde"]), row["por"])

    def salvar_geral(self, g: EstadoGeral) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE controle_geral SET pausa_geral = ?, panico = ?, desde = ?, por = ? WHERE id = 1",
                (int(g.pausa_geral), int(g.panico), to_db(g.desde) if g.desde else None, g.por),
            )


class SqlitePreferenciasRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def todas(self, usuario: str) -> dict[str, str]:
        with self._db.connect() as conn:
            rows = conn.execute("SELECT chave, valor_json FROM preferencias WHERE usuario = ?", (usuario,)).fetchall()
        return {r["chave"]: r["valor_json"] for r in rows}

    def gravar(self, usuario: str, chave: str, valor_json: str, em: datetime) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO preferencias (usuario, chave, valor_json, atualizado_em) VALUES (?, ?, ?, ?)"
                " ON CONFLICT(usuario, chave) DO UPDATE SET valor_json = excluded.valor_json,"
                " atualizado_em = excluded.atualizado_em",
                (usuario, chave, valor_json, to_db(em)),
            )

    def apagar(self, usuario: str, chave: str) -> None:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM preferencias WHERE usuario = ? AND chave = ?", (usuario, chave))

    def alguem_com(self, chave: str, valor_json: str) -> bool:
        with self._db.connect() as conn:
            r = conn.execute(
                "SELECT 1 FROM preferencias WHERE chave = ? AND valor_json = ? LIMIT 1", (chave, valor_json)
            ).fetchone()
        return r is not None
