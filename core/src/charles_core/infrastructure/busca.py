"""Busca universal no SQLite (FTS5, migração 012). O índice é mantido por gatilhos; aqui só se lê."""

from __future__ import annotations

import json

from ..domain.busca import Fonte, Resultado, separar_trechos
from .db import Database, from_db_required

# SQL fixo (nada montado com texto de fora). snippet(tabela, coluna, início, fim, reticências,
# palavras): coluna -1 = a que casou melhor; char(2)/char(3) = domain.busca.INICIO/FIM.
_SQL = """
SELECT fonte, ref, agente, em, titulo,
       snippet(busca, -1, char(2), char(3), '…', 16) AS trecho
FROM busca
WHERE busca MATCH ?
  AND fonte IN (SELECT value FROM json_each(?))
  AND (? IS NULL OR agente = ?)
ORDER BY rank
LIMIT ?
"""


class SqliteBuscaRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def buscar(self, consulta: str, fontes: frozenset[Fonte], limite: int, agente: str | None) -> list[Resultado]:
        if not fontes:
            return []
        args = (consulta, json.dumps(sorted(fontes)), agente, agente, limite)
        with self._db.connect() as conn:
            linhas = conn.execute(_SQL, args).fetchall()
        return [
            Resultado(
                Fonte(r["fonte"]),
                int(r["ref"]),
                r["agente"],
                from_db_required(r["em"]),
                r["titulo"] or "",
                separar_trechos(r["trecho"] or ""),
            )
            for r in linhas
        ]
