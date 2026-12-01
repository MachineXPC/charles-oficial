"""Notas no SQLite (migração 013). A busca é mantida pelos gatilhos da própria migração."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace

from ..domain.notas import Escopo, EstadoNota, Nota, Origem
from .db import Database, from_db_required, to_db


def _nota(r: sqlite3.Row) -> Nota:
    return Nota(
        id=r["id"],
        escopo=Escopo(r["escopo"]),
        alvo=r["alvo"],
        titulo=r["titulo"],
        texto=r["texto"],
        tags=tuple(json.loads(r["tags"])),
        origem=Origem(r["origem"]),
        estado=EstadoNota(r["estado"]),
        contexto=bool(r["contexto"]),
        autor=r["autor"],
        criada_em=from_db_required(r["criada_em"]),
        atualizada_em=from_db_required(r["atualizada_em"]),
    )


class SqliteNotasRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def criar(self, n: Nota) -> Nota:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO notas (escopo, alvo, titulo, texto, tags, origem, estado, contexto, autor,"
                " criada_em, atualizada_em) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    n.escopo.value,
                    n.alvo,
                    n.titulo,
                    n.texto,
                    json.dumps(list(n.tags)),
                    n.origem.value,
                    n.estado.value,
                    int(n.contexto),
                    n.autor,
                    to_db(n.criada_em),
                    to_db(n.atualizada_em),
                ),
            )
            rid = int(cur.lastrowid or 0)
        return replace(n, id=rid)

    def salvar(self, n: Nota) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE notas SET titulo = ?, texto = ?, tags = ?, estado = ?, contexto = ?, atualizada_em = ?"
                " WHERE id = ?",
                (
                    n.titulo,
                    n.texto,
                    json.dumps(list(n.tags)),
                    n.estado.value,
                    int(n.contexto),
                    to_db(n.atualizada_em),
                    n.id,
                ),
            )

    def obter(self, nid: int) -> Nota | None:
        with self._db.connect() as conn:
            r = conn.execute("SELECT * FROM notas WHERE id = ?", (nid,)).fetchone()
        return _nota(r) if r else None

    def apagar(self, nid: int) -> bool:
        with self._db.transaction() as conn:
            return conn.execute("DELETE FROM notas WHERE id = ?", (nid,)).rowcount > 0

    def listar(
        self,
        escopo: Escopo | None,
        alvo: str | None,
        estado: EstadoNota | None,
        tag: str | None,
        limite: int,
    ) -> list[Nota]:
        # SQL fixo: cada filtro é "(? IS NULL OR coluna = ?)".
        sql = (
            "SELECT * FROM notas WHERE (? IS NULL OR escopo = ?) AND (? IS NULL OR alvo = ?)"
            " AND (? IS NULL OR estado = ?)"
            " AND (? IS NULL OR EXISTS (SELECT 1 FROM json_each(notas.tags) WHERE value = ?))"
            " ORDER BY atualizada_em DESC, id DESC LIMIT ?"
        )
        e = escopo.value if escopo else None
        s = estado.value if estado else None
        with self._db.connect() as conn:
            linhas = conn.execute(sql, (e, e, alvo, alvo, s, s, tag, tag, limite)).fetchall()
        return [_nota(r) for r in linhas]

    def sugeridas_de(self, agente: str) -> int:
        with self._db.connect() as conn:
            r = conn.execute(
                "SELECT count(*) AS n FROM notas WHERE origem = 'agente' AND autor = ? AND estado = 'sugerida'",
                (agente,),
            ).fetchone()
        return int(r["n"])
