"""Recorrências de missão no SQLite (migração 018)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from ..domain.agenda import Horario, ler_horario
from ..domain.recorrencias import Recorrencia
from .db import Database, from_db_required, to_db


def _rec(r: sqlite3.Row) -> Recorrencia:
    return Recorrencia(
        id=r["id"],
        modelo_id=r["modelo_id"],
        horario=ler_horario(r["horario"]),
        ativa=bool(r["ativa"]),
        ultima_em=from_db_required(r["ultima_em"]),
        ultima_missao=r["ultima_missao"],
        autor=r["autor"],
        criada_em=from_db_required(r["criada_em"]),
    )


class SqliteRecorrencias:
    def __init__(self, db: Database) -> None:
        self._db = db

    def listar(self) -> list[Recorrencia]:
        with self._db.connect() as conn:
            linhas = conn.execute("SELECT * FROM recorrencias ORDER BY id").fetchall()
        return [_rec(r) for r in linhas]

    def criar(self, modelo_id: int, horario: Horario, autor: str, agora: datetime) -> Recorrencia:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO recorrencias (modelo_id, horario, ultima_em, autor, criada_em) VALUES (?, ?, ?, ?, ?)",
                (modelo_id, str(horario), to_db(agora), autor, to_db(agora)),
            )
            r = conn.execute("SELECT * FROM recorrencias WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _rec(r)

    def ativar(self, rid: int, ativa: bool) -> bool:
        with self._db.transaction() as conn:
            return conn.execute("UPDATE recorrencias SET ativa = ? WHERE id = ?", (int(ativa), rid)).rowcount > 0

    def marcar(self, rid: int, em: datetime, missao: int | None) -> None:
        """Vez tratada: `missao` é a criada agora (ou None quando pulou — mantém a anterior)."""
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE recorrencias SET ultima_em = ?, ultima_missao = COALESCE(?, ultima_missao) WHERE id = ?",
                (to_db(em), missao, rid),
            )

    def apagar(self, rid: int) -> bool:
        with self._db.transaction() as conn:
            return conn.execute("DELETE FROM recorrencias WHERE id = ?", (rid,)).rowcount > 0
