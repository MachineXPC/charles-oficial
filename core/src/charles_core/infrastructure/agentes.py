"""Agentes e decisões no SQLite."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from ..domain.agentes import (
    Agente,
    Decisao,
    Estado,
    EstadoPasso,
    Mensagem,
    Passo,
    Risco,
    StatusDecisao,
    TipoDecisao,
)
from .db import Database, from_db, from_db_required, to_db

_ESTADOS_GRAVADOS = {Estado.TRABALHANDO, Estado.AGUARDANDO, Estado.OCIOSO, Estado.ENCERRADO}


def _agente(r: sqlite3.Row) -> Agente:
    try:
        plano = tuple(Passo(str(p["texto"]), EstadoPasso(p["estado"])) for p in json.loads(r["plano"]))
    except (ValueError, KeyError, TypeError):
        plano = ()
    return Agente(
        nome=r["nome"],
        estado=Estado(r["estado"]),
        sessao=r["sessao"],
        worktree=r["worktree"],
        branch=r["branch"],
        modo_permissao=r["modo_permissao"],
        ultima_acao=r["ultima_acao"],
        plano=plano,
        iniciado_em=from_db_required(r["iniciado_em"]),
        atualizado_em=from_db_required(r["atualizado_em"]),
    )


def _decisao(r: sqlite3.Row) -> Decisao:
    try:
        opcoes = tuple(str(o) for o in json.loads(r["opcoes"]))
    except (ValueError, TypeError):
        opcoes = ()
    return Decisao(
        id=r["id"],
        agente=r["agente"],
        chave=r["chave"],
        tipo=TipoDecisao(r["tipo"]),
        ferramenta=r["ferramenta"],
        resumo=r["resumo"],
        detalhe=r["detalhe"],
        risco=Risco(r["risco"]),
        opcoes=opcoes,
        status=StatusDecisao(r["status"]),
        criada_em=from_db_required(r["criada_em"]),
        resolvida_em=from_db(r["resolvida_em"]),
        resolvida_por=r["resolvida_por"],
        resposta=r["resposta"],
    )


def _mensagem(r: sqlite3.Row) -> Mensagem:
    return Mensagem(
        id=r["id"],
        agente=r["agente"],
        texto=r["texto"],
        autor=r["autor"],
        criada_em=from_db_required(r["criada_em"]),
        entregue_em=from_db(r["entregue_em"]),
    )


class SqliteAgentesRepository:
    MAX_AGENTES = 50  # acima disso, os encerrados mais antigos saem
    MAX_RESOLVIDAS = 300  # histórico de decisões já resolvidas

    def __init__(self, db: Database) -> None:
        self._db = db

    # ------------------------------------------------------------ agentes
    def agente(self, nome: str) -> Agente | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM agentes WHERE nome = ?", (nome,)).fetchone()
        return _agente(row) if row else None

    def agentes(self) -> list[Agente]:
        with self._db.connect() as conn:
            rows = conn.execute("SELECT * FROM agentes ORDER BY atualizado_em DESC").fetchall()
        return [_agente(r) for r in rows]

    def salvar(self, a: Agente) -> None:
        if a.estado not in _ESTADOS_GRAVADOS:  # pragma: no cover - SEM_SINAL é só exibição
            raise ValueError(f"estado não gravável: {a.estado}")
        plano = json.dumps([{"texto": p.texto, "estado": p.estado.value} for p in a.plano], ensure_ascii=False)
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO agentes (nome, estado, sessao, worktree, branch, modo_permissao, ultima_acao, plano,"
                " iniciado_em, atualizado_em) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(nome) DO UPDATE SET estado = excluded.estado, sessao = excluded.sessao,"
                " worktree = excluded.worktree, branch = excluded.branch, modo_permissao = excluded.modo_permissao,"
                " ultima_acao = excluded.ultima_acao, plano = excluded.plano, iniciado_em = excluded.iniciado_em,"
                " atualizado_em = excluded.atualizado_em",
                (
                    a.nome,
                    a.estado.value,
                    a.sessao,
                    a.worktree,
                    a.branch,
                    a.modo_permissao,
                    a.ultima_acao[:300] if a.ultima_acao else None,
                    plano,
                    to_db(a.iniciado_em),
                    to_db(a.atualizado_em),
                ),
            )
            conn.execute(
                "DELETE FROM agentes WHERE estado = 'encerrado' AND nome NOT IN"
                " (SELECT nome FROM agentes ORDER BY atualizado_em DESC LIMIT ?)",
                (self.MAX_AGENTES,),
            )

    # ------------------------------------------------------------ decisões
    def abrir(
        self,
        agente: str,
        chave: str,
        tipo: TipoDecisao,
        ferramenta: str | None,
        resumo: str,
        detalhe: str | None,
        risco: Risco,
        opcoes: tuple[str, ...],
        em: datetime,
    ) -> Decisao | None:
        """Cria a decisão pendente. Se a mesma (agente + chave) já está pendente, devolve None."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO decisoes (agente, chave, tipo, ferramenta, resumo, detalhe, risco, opcoes,"
                " status, criada_em) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pendente', ?)",
                (
                    agente,
                    chave,
                    tipo.value,
                    ferramenta,
                    resumo,
                    detalhe,
                    risco.value,
                    json.dumps(list(opcoes), ensure_ascii=False),
                    to_db(em),
                ),
            )
            if cur.rowcount == 0:
                return None
            row = conn.execute("SELECT * FROM decisoes WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _decisao(row)

    def resolver(
        self,
        agente: str,
        chave: str,
        status: StatusDecisao,
        por: str,
        em: datetime,
        resposta: str | None = None,
    ) -> Decisao | None:
        """Resolve a decisão pendente (agente + chave). Atômico: UPDATE ... WHERE status = 'pendente'.
        Se duas pessoas (ou o terminal e o painel) resolverem ao mesmo tempo, só a primeira vale —
        a outra recebe None. É a regra "o primeiro clique vence"."""
        with self._db.transaction() as conn:
            row = conn.execute(
                "UPDATE decisoes SET status = ?, resolvida_em = ?, resolvida_por = ?, resposta = ?"
                " WHERE agente = ? AND chave = ? AND status = 'pendente' RETURNING *",
                (status.value, to_db(em), por, resposta, agente, chave),
            ).fetchone()
        return _decisao(row) if row else None

    def expirar(self, agente: str, em: datetime, por: str) -> int:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "UPDATE decisoes SET status = 'expirada', resolvida_em = ?, resolvida_por = ?"
                " WHERE agente = ? AND status = 'pendente'",
                (to_db(em), por, agente),
            )
            conn.execute(
                "DELETE FROM decisoes WHERE status != 'pendente' AND id NOT IN"
                " (SELECT id FROM decisoes WHERE status != 'pendente' ORDER BY id DESC LIMIT ?)",
                (self.MAX_RESOLVIDAS,),
            )
            return cur.rowcount

    def pendentes(self) -> list[Decisao]:
        with self._db.connect() as conn:
            rows = conn.execute("SELECT * FROM decisoes WHERE status = 'pendente' ORDER BY criada_em, id").fetchall()
        return [_decisao(r) for r in rows]

    def resolvidas(self, limite: int) -> list[Decisao]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM decisoes WHERE status != 'pendente' ORDER BY resolvida_em DESC, id DESC LIMIT ?",
                (limite,),
            ).fetchall()
        return [_decisao(r) for r in rows]

    def decisao(self, decisao_id: int) -> Decisao | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM decisoes WHERE id = ?", (decisao_id,)).fetchone()
        return _decisao(row) if row else None

    def ultima(self, agente: str, chave: str) -> Decisao | None:
        """A decisão mais recente desta ação (é o que o hook consulta enquanto espera você)."""
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM decisoes WHERE agente = ? AND chave = ? ORDER BY id DESC LIMIT 1", (agente, chave)
            ).fetchone()
        return _decisao(row) if row else None

    # ------------------------------------------------------------ modo
    def config(self, chave: str) -> str | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT valor FROM agentes_config WHERE chave = ?", (chave,)).fetchone()
        return str(row["valor"]) if row else None

    def salvar_config(self, chave: str, valor: str) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO agentes_config (chave, valor) VALUES (?, ?)"
                " ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor",
                (chave, valor),
            )

    # ------------------------------------------------------------ chat
    MAX_MENSAGENS = 500

    def enviar(self, agente: str, texto: str, autor: str, em: datetime) -> Mensagem:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO agentes_mensagens (agente, texto, autor, criada_em) VALUES (?, ?, ?, ?)",
                (agente, texto, autor, to_db(em)),
            )
            row = conn.execute("SELECT * FROM agentes_mensagens WHERE id = ?", (cur.lastrowid,)).fetchone()
            conn.execute(
                "DELETE FROM agentes_mensagens WHERE id <= (SELECT MAX(id) FROM agentes_mensagens) - ?",
                (self.MAX_MENSAGENS,),
            )
        return _mensagem(row)

    def retirar(self, agente: str, em: datetime) -> list[Mensagem]:
        """Entrega as mensagens pendentes do agente. Atômico: cada mensagem é entregue uma vez só."""
        with self._db.transaction() as conn:
            rows = conn.execute(
                "UPDATE agentes_mensagens SET entregue_em = ? WHERE agente = ? AND entregue_em IS NULL RETURNING *",
                (to_db(em), agente),
            ).fetchall()
        return sorted((_mensagem(r) for r in rows), key=lambda m: m.id)

    def mensagens(self, limite: int) -> list[Mensagem]:
        with self._db.connect() as conn:
            rows = conn.execute("SELECT * FROM agentes_mensagens ORDER BY id DESC LIMIT ?", (limite,)).fetchall()
        return [_mensagem(r) for r in rows]
