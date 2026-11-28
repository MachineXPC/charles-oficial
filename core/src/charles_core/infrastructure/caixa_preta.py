"""Caixa-preta no SQLite (migração 011). Inserir lê o último hash e grava na MESMA transação
(BEGIN IMMEDIATE): dois registros ao mesmo tempo nunca apontam para o mesmo anterior."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from ..domain.caixa_preta import GENESE, Registro, calcular_hash
from ..domain.log import FiltroLog
from ..domain.uso import EventoUso
from .db import Database, from_db_required, like_literal, to_db


def _registro(r: sqlite3.Row) -> Registro:
    return Registro(
        r["id"], from_db_required(r["em"]), r["agente"], r["tipo"], r["texto"], r["hash_anterior"], r["hash"]
    )


class SqliteCaixaPretaRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def acrescentar(self, em: datetime, agente: str, tipo: str, texto: str) -> Registro:
        with self._db.transaction() as conn:
            ultimo = conn.execute("SELECT hash FROM caixa_preta ORDER BY id DESC LIMIT 1").fetchone()
            anterior = ultimo["hash"] if ultimo else GENESE
            h = calcular_hash(anterior, em, agente, tipo, texto)
            cur = conn.execute(
                "INSERT INTO caixa_preta (em, agente, tipo, texto, hash_anterior, hash) VALUES (?, ?, ?, ?, ?, ?)",
                (to_db(em), agente, tipo, texto, anterior, h),
            )
            rid = int(cur.lastrowid or 0)
        return Registro(rid, em, agente, tipo, texto, anterior, h)

    def listar(self, limite: int, agente: str | None = None, antes_de: int | None = None) -> list[Registro]:
        sql = "SELECT * FROM caixa_preta WHERE 1 = 1"
        args: list[object] = []
        if agente:
            sql += " AND agente = ?"
            args.append(agente)
        if antes_de:
            sql += " AND id < ?"
            args.append(antes_de)
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(limite)
        with self._db.connect() as conn:
            return [_registro(r) for r in conn.execute(sql, args).fetchall()]

    def filtrar(self, f: FiltroLog) -> list[Registro]:
        onde, args = ["1 = 1"], list[object]()
        if f.agente:
            onde.append("agente = ?")
            args.append(f.agente)
        if f.tipos:
            onde.append(f"tipo IN ({', '.join('?' * len(f.tipos))})")
            args += list(f.tipos)
        if f.texto:
            onde.append("texto LIKE ? ESCAPE '\\'")
            args.append("%" + like_literal(f.texto) + "%")
        if f.antes_de:
            onde.append("id < ?")
            args.append(f.antes_de)
        if f.depois_de:
            onde.append("id > ?")
            args.append(f.depois_de)
        sql = f"SELECT * FROM caixa_preta WHERE {' AND '.join(onde)} ORDER BY id DESC LIMIT ?"  # noqa: S608 - trechos fixos
        with self._db.connect() as conn:
            return [_registro(r) for r in conn.execute(sql, [*args, f.limite]).fetchall()]

    def todos(self) -> list[Registro]:
        with self._db.connect() as conn:
            return [_registro(r) for r in conn.execute("SELECT * FROM caixa_preta ORDER BY id").fetchall()]

    def eventos_desde(self, desde: datetime, tipos: tuple[str, ...]) -> list[EventoUso]:
        """Só agente, hora e tipo (sem o texto): o uso não precisa ler o conteúdo."""
        with self._db.connect() as conn:
            linhas = conn.execute(
                "SELECT agente, em, tipo FROM caixa_preta WHERE em >= ?"
                " AND tipo IN (SELECT value FROM json_each(?)) ORDER BY id",
                (to_db(desde), json.dumps(list(tipos))),
            ).fetchall()
        return [EventoUso(r["agente"], from_db_required(r["em"]), r["tipo"]) for r in linhas]

    def podar(self, antes_de: datetime, manter_linhas: int) -> int:
        """Apaga o que passou dos dias OU das linhas. Sempre do começo da cadeia (os mais antigos)."""
        with self._db.transaction() as conn:
            n = conn.execute("DELETE FROM caixa_preta WHERE em < ?", (to_db(antes_de),)).rowcount
            n += conn.execute(
                "DELETE FROM caixa_preta WHERE id <= (SELECT max(id) FROM caixa_preta) - ?", (manter_linhas,)
            ).rowcount
        return n
