"""Missões no SQLite (migração 017). A busca é mantida pelos gatilhos da própria migração."""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime
from typing import Any

from ..domain.missoes import Coleira, DadosMissao, EstadoMissao, Missao, Prioridade
from ..domain.uso import Orcamento
from .db import Database, from_db_required, to_db


def _coleira_json(c: Coleira) -> str:
    return json.dumps({"pastas": list(c.pastas), "ferramentas": list(c.ferramentas), "horario": c.horario})


def _coleira(texto: str) -> Coleira:
    d: dict[str, Any] = json.loads(texto or "{}")
    h = d.get("horario")
    return Coleira(tuple(d.get("pastas", ())), tuple(d.get("ferramentas", ())), (int(h[0]), int(h[1])) if h else None)


def _missao(r: sqlite3.Row) -> Missao:
    dados = DadosMissao(
        titulo=r["titulo"],
        objetivo=r["objetivo"],
        criterios=tuple(json.loads(r["criterios"])),
        prioridade=Prioridade(r["prioridade"]),
        prazo=date.fromisoformat(r["prazo"]) if r["prazo"] else None,
        orcamento=Orcamento(r["max_acoes"], r["max_minutos"]),
        coleira=_coleira(r["coleira"]),
        repositorio=r["repositorio"],
        projeto_id=r["projeto_id"],
    )
    return Missao(
        id=r["id"],
        dados=dados,
        estado=EstadoMissao(r["estado"]),
        criada_em=from_db_required(r["criada_em"]),
        atualizada_em=from_db_required(r["atualizada_em"]),
        agente=r["agente"],
        branch=r["branch"],
        antes_da_pausa=EstadoMissao(r["antes_da_pausa"]) if r["antes_da_pausa"] else None,
        motivo_pausa=r["motivo_pausa"],
    )


class SqliteMissoesRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def criar(self, d: DadosMissao, autor: str, agora: datetime) -> Missao:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO missoes (titulo, objetivo, criterios, prioridade, prazo, max_acoes, max_minutos,"
                " coleira, repositorio, projeto_id, autor, criada_em, atualizada_em)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    d.titulo,
                    d.objetivo,
                    json.dumps(list(d.criterios)),
                    d.prioridade.value,
                    d.prazo.isoformat() if d.prazo else None,
                    d.orcamento.max_acoes,
                    d.orcamento.max_minutos,
                    _coleira_json(d.coleira),
                    d.repositorio,
                    d.projeto_id,
                    autor,
                    to_db(agora),
                    to_db(agora),
                ),
            )
            mid = int(cur.lastrowid or 0)
        m = self.obter(mid)
        if m is None:  # pragma: no cover - acabou de ser inserida na mesma conexão
            raise RuntimeError("missão recém-criada não encontrada")
        return m

    def obter(self, mid: int) -> Missao | None:
        with self._db.connect() as conn:
            r = conn.execute("SELECT * FROM missoes WHERE id = ?", (mid,)).fetchone()
        return _missao(r) if r else None

    def por_agente(self, agente: str) -> Missao | None:
        with self._db.connect() as conn:
            r = conn.execute("SELECT * FROM missoes WHERE agente = ?", (agente,)).fetchone()
        return _missao(r) if r else None

    def listar(self, estados: frozenset[EstadoMissao] | None = None, limite: int = 200) -> list[Missao]:
        with self._db.connect() as conn:
            linhas = conn.execute(
                "SELECT * FROM missoes ORDER BY CASE prioridade WHEN 'alta' THEN 0 WHEN 'media' THEN 1 ELSE 2 END,"
                " atualizada_em DESC, id DESC LIMIT ?",
                (limite if estados is None else 10_000,),
            ).fetchall()
        ms = [_missao(r) for r in linhas]
        return ms if estados is None else [m for m in ms if m.estado in estados][:limite]

    def salvar(self, m: Missao) -> None:
        """Grava o que muda depois de criada: estado, pausa, agente, branch."""
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE missoes SET estado = ?, antes_da_pausa = ?, motivo_pausa = ?, agente = ?, branch = ?,"
                " atualizada_em = ? WHERE id = ?",
                (
                    m.estado.value,
                    m.antes_da_pausa.value if m.antes_da_pausa else None,
                    m.motivo_pausa,
                    m.agente,
                    m.branch,
                    to_db(m.atualizada_em),
                    m.id,
                ),
            )

    # ------------------------------------------------------------ linha do tempo
    def registrar_evento(
        self,
        mid: int,
        em: datetime,
        tipo: str,
        por: str,
        de: EstadoMissao | None = None,
        para: EstadoMissao | None = None,
        texto: str | None = None,
    ) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO missao_eventos (missao_id, em, tipo, de, para, por, texto) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (mid, to_db(em), tipo, de.value if de else None, para.value if para else None, por, texto),
            )

    def eventos(self, mid: int, limite: int = 200) -> list[dict[str, Any]]:
        with self._db.connect() as conn:
            linhas = conn.execute(
                "SELECT * FROM missao_eventos WHERE missao_id = ? ORDER BY id DESC LIMIT ?", (mid, limite)
            ).fetchall()
        return [
            {
                "id": r["id"],
                "em": from_db_required(r["em"]),
                "tipo": r["tipo"],
                "de": r["de"],
                "para": r["para"],
                "por": r["por"],
                "texto": r["texto"],
            }
            for r in linhas
        ]

    def eventos_desde(self, desde: datetime, limite: int = 1000) -> list[dict[str, Any]]:
        with self._db.connect() as conn:
            linhas = conn.execute(
                "SELECT * FROM missao_eventos WHERE em >= ? ORDER BY id LIMIT ?", (to_db(desde), limite)
            ).fetchall()
        return [
            {
                "missao_id": r["missao_id"],
                "em": from_db_required(r["em"]),
                "tipo": r["tipo"],
                "de": r["de"],
                "para": r["para"],
                "texto": r["texto"],
            }
            for r in linhas
        ]

    # ------------------------------------------------------------ plano aprovado
    def salvar_plano(self, mid: int, passos: list[str]) -> None:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM missao_plano WHERE missao_id = ?", (mid,))
            conn.executemany(
                "INSERT INTO missao_plano (missao_id, ordem, texto) VALUES (?, ?, ?)",
                [(mid, i, t) for i, t in enumerate(passos, 1)],
            )

    def plano(self, mid: int) -> list[str]:
        with self._db.connect() as conn:
            linhas = conn.execute(
                "SELECT texto FROM missao_plano WHERE missao_id = ? ORDER BY ordem", (mid,)
            ).fetchall()
        return [r["texto"] for r in linhas]

    # ------------------------------------------------------------ relatório de entrega
    def salvar_relatorio(self, mid: int, em: datetime, conteudo: dict[str, Any]) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO missao_relatorios (missao_id, em, conteudo) VALUES (?, ?, ?)"
                " ON CONFLICT (missao_id) DO UPDATE SET em = excluded.em, conteudo = excluded.conteudo",
                (mid, to_db(em), json.dumps(conteudo, ensure_ascii=False)),
            )

    def relatorio(self, mid: int) -> dict[str, Any] | None:
        with self._db.connect() as conn:
            r = conn.execute("SELECT em, conteudo FROM missao_relatorios WHERE missao_id = ?", (mid,)).fetchone()
        if not r:
            return None
        c: dict[str, Any] = json.loads(r["conteudo"])
        return {**c, "em": from_db_required(r["em"])}

    # ------------------------------------------------------------ dependências
    def dependencias(self) -> list[tuple[int, int]]:
        with self._db.connect() as conn:
            linhas = conn.execute("SELECT missao_id, depende_de FROM missao_dependencias").fetchall()
        return [(r["missao_id"], r["depende_de"]) for r in linhas]

    def adicionar_dependencia(self, mid: int, depende_de: int) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO missao_dependencias (missao_id, depende_de) VALUES (?, ?)", (mid, depende_de)
            )

    def remover_dependencia(self, mid: int, depende_de: int) -> bool:
        with self._db.transaction() as conn:
            return (
                conn.execute(
                    "DELETE FROM missao_dependencias WHERE missao_id = ? AND depende_de = ?", (mid, depende_de)
                ).rowcount
                > 0
            )
