"""Implementação SQLite do repositório multiagente (migração 024)."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from ..domain.multiagente import (
    EstadoExecucao,
    EstadoPlanoMultiagente,
    EstadoTarefaAgente,
    ExecucaoTarefa,
    HistoricoTransicao,
    LimitesOrquestrador,
    LimitesTarefa,
    PlanoMultiagente,
    Revisao,
    TarefaAgente,
)
from .db import Database, from_db, from_db_required, to_db


def _limites_from_row(row: dict[str, Any]) -> LimitesTarefa:
    return LimitesTarefa.from_json(row["limites_json"])


def _limites_to_json(limites: LimitesTarefa) -> str:
    return limites.to_json()


def _parse_json_array(data: str | None) -> tuple[str, ...]:
    if not data:
        return ()
    try:
        return tuple(json.loads(data))
    except json.JSONDecodeError:
        return ()


def _parse_json_object(data: str | None) -> dict[str, Any]:
    if not data:
        return {}
    try:
        result: dict[str, Any] = json.loads(data)
        return result
    except json.JSONDecodeError:
        return {}


def _plano_from_row(row: dict[str, Any]) -> PlanoMultiagente:
    return PlanoMultiagente(
        id=row["id"],
        missao_id=row["missao_id"],
        objetivo=row["objetivo"],
        versao=row["versao"],
        estado=EstadoPlanoMultiagente(row["estado"]),
        criado_por=row["criado_por"],
        criado_em=from_db_required(row["criado_em"]),
        atualizado_em=from_db_required(row["atualizado_em"]),
    )


def _tarefa_from_row(row: dict[str, Any]) -> TarefaAgente:
    return TarefaAgente(
        id=row["id"],
        plano_id=row["plano_id"],
        tarefa_id=row["tarefa_id"],
        papel=row["papel"],
        objetivo=row["objetivo"],
        dependencias=_parse_json_array(row["dependencias"]),
        limites=_limites_from_row(row),
        estado=EstadoTarefaAgente(row["estado"]),
        tentativas=row["tentativas"],
        max_tentativas=row["max_tentativas"],
        criado_em=from_db_required(row["criado_em"]),
        iniciada_em=from_db(row["iniciada_em"]),
        concluida_em=from_db(row["concluida_em"]),
        resultado=_parse_json_object(row["resultado_json"]),
        erro=row["erro"],
    )


def _execucao_from_row(row: dict[str, Any]) -> ExecucaoTarefa:
    return ExecucaoTarefa(
        id=row["id"],
        tarefa_id=row["tarefa_id"],
        tentativa=row["tentativa"],
        agente_nome=row["agente_nome"],
        ferramentas_permitidas=_parse_json_array(row["ferramentas_json"]),
        entrada=_parse_json_object(row["entrada_json"]),
        saida=_parse_json_object(row["saida_json"]),
        estado=EstadoExecucao(row["estado"]),
        erro=row["erro"],
        iniciada_em=from_db_required(row["iniciada_em"]),
        concluida_em=from_db(row["concluida_em"]),
    )


def _revisao_from_row(row: dict[str, Any]) -> Revisao:
    return Revisao(
        id=row["id"],
        tarefa_reviewer_id=row["tarefa_id"],
        tarefa_executada_id=row["tarefa_executada_id"],
        execucao_id=row["execucao_id"],
        aprovada=bool(row["aprovada"]),
        criterios=_parse_json_array(row["criterios_json"]),
        evidencias=tuple(json.loads(row["evidencias_json"]) if row["evidencias_json"] else []),
        problemas=_parse_json_array(row["problemas_json"]),
        justificativa=row["justificativa"],
        necessita_reexecucao=bool(row["necessita_reexecucao"]),
        recomendacoes=_parse_json_array(row["recomendacoes_json"]),
        rodada=row["rodada"],
        max_rodadas=row["max_rodadas"],
        criada_em=from_db_required(row["criada_em"]),
    )


def _historico_from_row(row: dict[str, Any]) -> HistoricoTransicao:
    return HistoricoTransicao(
        id=row["id"],
        plano_id=row["plano_id"],
        tarefa_id=row["tarefa_id"] if row["tarefa_id"] is not None else None,
        de_estado=row["de_estado"],
        para_estado=row["para_estado"],
        agente_responsavel=row["agente_responsavel"],
        detalhes=_parse_json_object(row["detalhes_json"]),
        em=from_db_required(row["em"]),
    )


def _limites_from_row_or_default(row: dict[str, Any]) -> LimitesOrquestrador:
    return LimitesOrquestrador(
        max_tentativas_execucao=int(row.get("max_tentativas_execucao", 3)),
        max_rodadas_revisao=int(row.get("max_rodadas_revisao", 3)),
        timeout_tarefa_segundos=int(row.get("timeout_tarefa_segundos", 1800)),
        timeout_missao_segundos=int(row.get("timeout_missao_segundos", 86400)),
        max_tarefas_simultaneas=int(row.get("max_tarefas_simultaneas", 5)),
        max_acoes_por_tarefa=int(row.get("max_acoes_por_tarefa", 50)),
        max_minutos_por_tarefa=int(row.get("max_minutos_por_tarefa", 30)),
    )


class SqliteMultiagenteRepository:
    """Repositório SQLite para o sistema multiagente."""

    def __init__(self, db: Database) -> None:
        self._db = db

    # ==================== PLANOS ====================

    def criar_plano(
        self,
        missao_id: int,
        objetivo: str,
        versao: int,
        estado: EstadoPlanoMultiagente,
        criado_por: str,
        agora: datetime,
    ) -> PlanoMultiagente:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO multiagente_planos "
                "(missao_id, objetivo, versao, estado, criado_por, criado_em, atualizado_em) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (missao_id, objetivo, versao, estado.value, criado_por, to_db(agora), to_db(agora)),
            )
            plano_id = int(cur.lastrowid or 0)
        plano = self.obter_plano(plano_id)
        if plano is None:
            raise RuntimeError("Plano recém-criado não encontrado")
        return plano

    def obter_plano(self, plano_id: int) -> PlanoMultiagente | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM multiagente_planos WHERE id = ?", (plano_id,)).fetchone()
        return _plano_from_row(row) if row else None

    def obter_plano_por_missao(self, missao_id: int, versao: int | None = None) -> PlanoMultiagente | None:
        with self._db.connect() as conn:
            if versao is not None:
                row = conn.execute(
                    "SELECT * FROM multiagente_planos WHERE missao_id = ? AND versao = ?",
                    (missao_id, versao),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM multiagente_planos WHERE missao_id = ? ORDER BY versao DESC LIMIT 1",
                    (missao_id,),
                ).fetchone()
        return _plano_from_row(row) if row else None

    def listar_planos(self, missao_id: int | None = None) -> list[PlanoMultiagente]:
        with self._db.connect() as conn:
            if missao_id is not None:
                rows = conn.execute(
                    "SELECT * FROM multiagente_planos WHERE missao_id = ? ORDER BY versao DESC", (missao_id,)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM multiagente_planos ORDER BY atualizado_em DESC LIMIT 100").fetchall()
        return [_plano_from_row(r) for r in rows]

    def atualizar_plano(
        self,
        plano_id: int,
        *,
        estado: EstadoPlanoMultiagente | None = None,
        objetivo: str | None = None,
        versao: int | None = None,
        agora: datetime,
    ) -> PlanoMultiagente:
        with self._db.transaction() as conn:
            updates = ["atualizado_em = ?"]
            params: list[Any] = [to_db(agora)]
            if estado is not None:
                updates.append("estado = ?")
                params.append(estado.value)
            if objetivo is not None:
                updates.append("objetivo = ?")
                params.append(objetivo)
            if versao is not None:
                updates.append("versao = ?")
                params.append(versao)
            params.append(plano_id)
            conn.execute(
                f"UPDATE multiagente_planos SET {', '.join(updates)} WHERE id = ?",  # noqa: S608
                params,
            )
        plano = self.obter_plano(plano_id)
        if plano is None:
            raise RuntimeError("Plano não encontrado após atualização")
        return plano

    def registrar_historico_plano(
        self,
        plano_id: int,
        de_estado: str | None,
        para_estado: str,
        agente_responsavel: str | None,
        detalhes: dict[str, Any] | None,
        agora: datetime,
    ) -> HistoricoTransicao:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO multiagente_historico "
                "(plano_id, tarefa_id, de_estado, para_estado, agente_responsavel, detalhes_json, em) "
                "VALUES (?, NULL, ?, ?, ?, ?, ?)",
                (
                    plano_id,
                    de_estado,
                    para_estado,
                    agente_responsavel,
                    json.dumps(detalhes, ensure_ascii=False) if detalhes else None,
                    to_db(agora),
                ),
            )
            hist_id = int(cur.lastrowid or 0)
        return HistoricoTransicao(
            id=hist_id,
            plano_id=plano_id,
            tarefa_id=None,
            de_estado=de_estado,
            para_estado=para_estado,
            agente_responsavel=agente_responsavel,
            detalhes=detalhes,
            em=agora,
        )

    def historico_plano(self, plano_id: int) -> list[HistoricoTransicao]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM multiagente_historico WHERE plano_id = ? AND tarefa_id IS NULL ORDER BY em",
                (plano_id,),
            ).fetchall()
        return [_historico_from_row(r) for r in rows]

    # ==================== TAREFAS ====================

    def criar_tarefa(
        self,
        plano_id: int,
        tarefa_id: str,
        papel: str,
        objetivo: str,
        dependencias: tuple[str, ...],
        limites: LimitesTarefa,
        estado: EstadoTarefaAgente,
        max_tentativas: int,
        agora: datetime,
    ) -> TarefaAgente:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO multiagente_tarefas "
                "(plano_id, tarefa_id, papel, objetivo, dependencias, limites_json, "
                "estado, tentativas, max_tentativas, criado_em) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?)",
                (
                    plano_id,
                    tarefa_id,
                    papel,
                    objetivo,
                    json.dumps(list(dependencias), ensure_ascii=False),
                    _limites_to_json(limites),
                    estado.value,
                    max_tentativas,
                    to_db(agora),
                ),
            )
            tarefa_db_id = int(cur.lastrowid or 0)
        tarefa = self.obter_tarefa(tarefa_db_id)
        if tarefa is None:
            raise RuntimeError("Tarefa recém-criada não encontrada")
        return tarefa

    def obter_tarefa(self, tarefa_id: int) -> TarefaAgente | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM multiagente_tarefas WHERE id = ?", (tarefa_id,)).fetchone()
        return _tarefa_from_row(row) if row else None

    def obter_tarefa_por_chave(self, plano_id: int, tarefa_id: str) -> TarefaAgente | None:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM multiagente_tarefas WHERE plano_id = ? AND tarefa_id = ?", (plano_id, tarefa_id)
            ).fetchone()
        return _tarefa_from_row(row) if row else None

    def listar_tarefas_plano(self, plano_id: int) -> list[TarefaAgente]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM multiagente_tarefas WHERE plano_id = ? ORDER BY id", (plano_id,)
            ).fetchall()
        return [_tarefa_from_row(r) for r in rows]

    def listar_tarefas_por_estado(self, plano_id: int, estado: EstadoTarefaAgente) -> list[TarefaAgente]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM multiagente_tarefas WHERE plano_id = ? AND estado = ? ORDER BY id",
                (plano_id, estado.value),
            ).fetchall()
        return [_tarefa_from_row(r) for r in rows]

    def atualizar_tarefa(
        self,
        tarefa_id: int,
        *,
        estado: EstadoTarefaAgente | None = None,
        tentativas: int | None = None,
        iniciada_em: datetime | None = None,
        concluida_em: datetime | None = None,
        resultado: dict[str, Any] | None = None,
        erro: str | None = None,
        agora: datetime,
    ) -> TarefaAgente:
        with self._db.transaction() as conn:
            updates = []
            params: list[Any] = []
            if estado is not None:
                updates.append("estado = ?")
                params.append(estado.value)
            if tentativas is not None:
                updates.append("tentativas = ?")
                params.append(tentativas)
            if iniciada_em is not None:
                updates.append("iniciada_em = ?")
                params.append(to_db(iniciada_em))
            if concluida_em is not None:
                updates.append("concluida_em = ?")
                params.append(to_db(concluida_em))
            if resultado is not None:
                updates.append("resultado_json = ?")
                params.append(json.dumps(resultado, ensure_ascii=False))
            if erro is not None:
                updates.append("erro = ?")
                params.append(erro)
            if not updates:
                tarefa = self.obter_tarefa(tarefa_id)
                if tarefa is None:
                    raise RuntimeError("Tarefa não encontrada")
                return tarefa
            params.append(tarefa_id)
            conn.execute(
                f"UPDATE multiagente_tarefas SET {', '.join(updates)} WHERE id = ?",  # noqa: S608
                params,
            )
        tarefa = self.obter_tarefa(tarefa_id)
        if tarefa is None:
            raise RuntimeError("Tarefa não encontrada após atualização")
        return tarefa

    def registrar_historico_tarefa(
        self,
        plano_id: int,
        tarefa_id: int,
        de_estado: str | None,
        para_estado: str,
        agente_responsavel: str | None,
        detalhes: dict[str, Any] | None,
        agora: datetime,
    ) -> HistoricoTransicao:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO multiagente_historico "
                "(plano_id, tarefa_id, de_estado, para_estado, agente_responsavel, detalhes_json, em) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    plano_id,
                    tarefa_id,
                    de_estado,
                    para_estado,
                    agente_responsavel,
                    json.dumps(detalhes, ensure_ascii=False) if detalhes else None,
                    to_db(agora),
                ),
            )
            hist_id = int(cur.lastrowid or 0)
        return HistoricoTransicao(
            id=hist_id,
            plano_id=plano_id,
            tarefa_id=tarefa_id,
            de_estado=de_estado,
            para_estado=para_estado,
            agente_responsavel=agente_responsavel,
            detalhes=detalhes,
            em=agora,
        )

    def historico_tarefa(self, tarefa_id: int) -> list[HistoricoTransicao]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM multiagente_historico WHERE tarefa_id = ? ORDER BY em", (tarefa_id,)
            ).fetchall()
        return [_historico_from_row(r) for r in rows]

    # ==================== EXECUÇÕES ====================

    def criar_execucao(
        self,
        tarefa_id: int,
        tentativa: int,
        agente_nome: str,
        ferramentas_permitidas: tuple[str, ...],
        entrada: dict[str, Any],
        agora: datetime,
    ) -> ExecucaoTarefa:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO multiagente_execucoes "
                "(tarefa_id, tentativa, agente_nome, ferramentas_json, entrada_json, estado, iniciada_em) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    tarefa_id,
                    tentativa,
                    agente_nome,
                    json.dumps(list(ferramentas_permitidas), ensure_ascii=False),
                    json.dumps(entrada, ensure_ascii=False),
                    EstadoExecucao.EM_ANDAMENTO.value,
                    to_db(agora),
                ),
            )
            exec_id = int(cur.lastrowid or 0)
        execucao = self.obter_execucao(exec_id)
        if execucao is None:
            raise RuntimeError("Execução recém-criada não encontrada")
        return execucao

    def obter_execucao(self, execucao_id: int) -> ExecucaoTarefa | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM multiagente_execucoes WHERE id = ?", (execucao_id,)).fetchone()
        return _execucao_from_row(row) if row else None

    def listar_execucoes_tarefa(self, tarefa_id: int) -> list[ExecucaoTarefa]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM multiagente_execucoes WHERE tarefa_id = ? ORDER BY tentativa", (tarefa_id,)
            ).fetchall()
        return [_execucao_from_row(r) for r in rows]

    def concluir_execucao(
        self,
        execucao_id: int,
        *,
        estado: EstadoExecucao,
        saida: dict[str, Any] | None = None,
        erro: str | None = None,
        agora: datetime,
    ) -> ExecucaoTarefa:
        with self._db.transaction() as conn:
            updates = ["estado = ?", "concluida_em = ?"]
            params: list[Any] = [estado.value, to_db(agora)]
            if saida is not None:
                updates.append("saida_json = ?")
                params.append(json.dumps(saida, ensure_ascii=False))
            if erro is not None:
                updates.append("erro = ?")
                params.append(erro)
            params.append(execucao_id)
            conn.execute(
                f"UPDATE multiagente_execucoes SET {', '.join(updates)} WHERE id = ?",  # noqa: S608
                params,
            )
        execucao = self.obter_execucao(execucao_id)
        if execucao is None:
            raise RuntimeError("Execução não encontrada após conclusão")
        return execucao

    # ==================== REVISÕES ====================

    def criar_revisao(
        self,
        tarefa_reviewer_id: int,
        tarefa_executada_id: int,
        execucao_id: int,
        aprovada: bool,
        criterios: tuple[str, ...],
        evidencias: tuple[dict[str, Any], ...],
        problemas: tuple[str, ...],
        justificativa: str,
        necessita_reexecucao: bool,
        recomendacoes: tuple[str, ...],
        rodada: int,
        max_rodadas: int,
        agora: datetime,
    ) -> Revisao:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO multiagente_revisoes "
                "(tarefa_id, tarefa_executada_id, execucao_id, aprovada, criterios_json, "
                "evidencias_json, problemas_json, justificativa, necessita_reexecucao, "
                "recomendacoes_json, rodada, max_rodadas, criada_em) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    tarefa_reviewer_id,
                    tarefa_executada_id,
                    execucao_id,
                    1 if aprovada else 0,
                    json.dumps(list(criterios), ensure_ascii=False),
                    json.dumps(list(evidencias), ensure_ascii=False),
                    json.dumps(list(problemas), ensure_ascii=False),
                    justificativa,
                    1 if necessita_reexecucao else 0,
                    json.dumps(list(recomendacoes), ensure_ascii=False),
                    rodada,
                    max_rodadas,
                    to_db(agora),
                ),
            )
            rev_id = int(cur.lastrowid or 0)
        revisao = self.obter_revisao(rev_id)
        if revisao is None:
            raise RuntimeError("Revisão recém-criada não encontrada")
        return revisao

    def obter_revisao(self, revisao_id: int) -> Revisao | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM multiagente_revisoes WHERE id = ?", (revisao_id,)).fetchone()
        return _revisao_from_row(row) if row else None

    def listar_revisoes_tarefa(self, tarefa_executada_id: int) -> list[Revisao]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM multiagente_revisoes WHERE tarefa_executada_id = ? ORDER BY rodada",
                (tarefa_executada_id,),
            ).fetchall()
        return [_revisao_from_row(r) for r in rows]

    def obter_ultima_revisao(self, tarefa_executada_id: int) -> Revisao | None:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM multiagente_revisoes WHERE tarefa_executada_id = ? ORDER BY rodada DESC LIMIT 1",
                (tarefa_executada_id,),
            ).fetchone()
        return _revisao_from_row(row) if row else None

    # ==================== LIMITES DO ORQUESTRADOR ====================

    def obter_limites(self) -> LimitesOrquestrador:
        with self._db.connect() as conn:
            rows = conn.execute("SELECT chave, valor FROM multiagente_limites").fetchall()
        limites_dict = {row["chave"]: row["valor"] for row in rows}
        return LimitesOrquestrador(
            max_tentativas_execucao=int(limites_dict.get("max_tentativas_execucao", "3")),
            max_rodadas_revisao=int(limites_dict.get("max_rodadas_revisao", "3")),
            timeout_tarefa_segundos=int(limites_dict.get("timeout_tarefa_segundos", "1800")),
            timeout_missao_segundos=int(limites_dict.get("timeout_missao_segundos", "86400")),
            max_tarefas_simultaneas=int(limites_dict.get("max_tarefas_simultaneas", "5")),
            max_acoes_por_tarefa=int(limites_dict.get("max_acoes_por_tarefa", "50")),
            max_minutos_por_tarefa=int(limites_dict.get("max_minutos_por_tarefa", "30")),
        )

    def atualizar_limite(self, chave: str, valor: str, descricao: str | None, agora: datetime) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE multiagente_limites SET valor = ?, "
                "descricao = COALESCE(?, descricao), atualizado_em = ? WHERE chave = ?",
                (valor, descricao, to_db(agora), chave),
            )

    # ==================== RECUPERAÇÃO APÓS REINÍCIO ====================

    def planos_interrompidos(self) -> list[PlanoMultiagente]:
        """Retorna planos que estavam em execução quando o sistema parou."""
        estados = (
            "'executando', 'em_revisao', 'validando', 'aguardando_aprovacao', 'aprovado'"
        )
        with self._db.connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM multiagente_planos WHERE estado IN ({estados}) "  # noqa: S608
                "ORDER BY atualizado_em DESC"
            ).fetchall()
        return [_plano_from_row(r) for r in rows]

    def tarefas_em_andamento(self, plano_id: int) -> list[TarefaAgente]:
        """Retorna tarefas que estavam em execução quando o sistema parou."""
        estados = "'planejando', 'executando', 'aguardando_aprovacao'"
        with self._db.connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM multiagente_tarefas WHERE plano_id = ? "  # noqa: S608
                f"AND estado IN ({estados}) ORDER BY id",
                (plano_id,),
            ).fetchall()
        return [_tarefa_from_row(r) for r in rows]

    def execucoes_sem_conclusao(self, tarefa_id: int) -> list[ExecucaoTarefa]:
        """Retorna execuções que não foram finalizadas (estado em_andamento)."""
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM multiagente_execucoes WHERE tarefa_id = ? "
                "AND estado = 'em_andamento' ORDER BY tentativa",
                (tarefa_id,),
            ).fetchall()
        return [_execucao_from_row(r) for r in rows]
