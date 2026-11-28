"""Regras ensinadas (migração 014) e a consulta de histórico para os precedentes."""

from __future__ import annotations

import sqlite3
from dataclasses import replace

from ..domain.agentes import Decisao
from ..domain.regras import Casamento, Efeito, Regra
from .agentes import _decisao
from .db import Database, from_db_required, to_db


def _regra(r: sqlite3.Row) -> Regra:
    return Regra(
        r["id"],
        Efeito(r["efeito"]),
        Casamento(r["casamento"]),
        r["padrao"],
        r["ferramenta"],
        r["agente"],
        r["motivo"],
        bool(r["ativa"]),
        r["criada_por"],
        from_db_required(r["criada_em"]),
    )


class SqliteRegrasRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def criar(self, r: Regra) -> Regra:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO regras_ensinadas (efeito, casamento, padrao, ferramenta, agente, motivo, ativa,"
                " criada_por, criada_em) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    r.efeito.value,
                    r.casamento.value,
                    r.padrao,
                    r.ferramenta,
                    r.agente,
                    r.motivo,
                    int(r.ativa),
                    r.criada_por,
                    to_db(r.criada_em),
                ),
            )
            rid = int(cur.lastrowid or 0)
        return replace(r, id=rid)

    def listar(self) -> list[Regra]:
        with self._db.connect() as conn:
            return [_regra(r) for r in conn.execute("SELECT * FROM regras_ensinadas ORDER BY id").fetchall()]

    def obter(self, rid: int) -> Regra | None:
        with self._db.connect() as conn:
            r = conn.execute("SELECT * FROM regras_ensinadas WHERE id = ?", (rid,)).fetchone()
        return _regra(r) if r else None

    def ativar(self, rid: int, ativa: bool) -> bool:
        with self._db.transaction() as conn:
            return conn.execute("UPDATE regras_ensinadas SET ativa = ? WHERE id = ?", (int(ativa), rid)).rowcount > 0

    def apagar(self, rid: int) -> bool:
        with self._db.transaction() as conn:
            return conn.execute("DELETE FROM regras_ensinadas WHERE id = ?", (rid,)).rowcount > 0

    def historico(self, ferramenta: str | None, limite: int) -> list[Decisao]:
        """Decisões já resolvidas com a mesma ferramenta (o filtro fino é a assinatura, no domínio)."""
        with self._db.connect() as conn:
            linhas = conn.execute(
                "SELECT * FROM decisoes WHERE ferramenta IS ? AND status IN ('aprovada', 'negada')"
                " ORDER BY resolvida_em DESC LIMIT ?",
                (ferramenta, limite),
            ).fetchall()
        return [_decisao(r) for r in linhas]
