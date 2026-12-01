"""Repositórios SQLite. Todo SQL é parametrizado (nunca concatenado) — sem SQL injection."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from datetime import date, datetime

from ..application.ports import AuditEntry, OutboxItem, TotpAttempt, TotpOutcome
from ..domain.auditoria import FiltroAuditoria
from ..domain.auth import ApiToken, Scope, Session, SessionKind, User
from ..domain.autorregeneracao import (
    Aplicacao,
    Aprovacao,
    CorrecaoCandidata,
    Diagnostico,
    Incidente,
    Recuperacao,
    Reproducao,
    ResultadoTestes,
    Revisao,
    Verificacao,
)
from ..domain.errors import NotFoundError, ValidationFailedError
from ..domain.monitoring import AlertSeverity
from ..domain.nexo import (
    Alternative,
    CapsuleManifest,
    DecisionNexo,
    Evidence,
    Experiment,
    Hypothesis,
    RetrospectPoint,
    TaskNexo,
)
from ..domain.notify import TrackedAlert
from ..domain.projects import (
    Activity,
    Entry,
    EntryDraft,
    EntryKind,
    EntryStatus,
    Progress,
    Project,
    ProjectDraft,
    ProjectStatus,
)
from ..domain.tasks import Column, Priority, Task, TaskDraft, ensure_wip_capacity
from .db import Database, from_db, from_db_required, like_literal, to_db


def _task(row: sqlite3.Row) -> Task:
    return Task(
        id=row["id"],
        title=row["title"],
        notes=row["notes"],
        column=Column(row["column_name"]),
        priority=Priority(row["priority"]),
        position=row["position"],
        created_at=from_db_required(row["created_at"]),
        updated_at=from_db_required(row["updated_at"]),
        completed_at=from_db(row["completed_at"]),
        project=row["project"],
        due_date=date.fromisoformat(row["due_date"]) if row["due_date"] else None,
        project_id=row["project_id"],
        parent_id=row["parent_id"],
    )


def _find_project(conn: sqlite3.Connection, name: str) -> sqlite3.Row | None:
    """Projeto pelo nome, sem diferenciar maiúsculas — inclusive acentuadas ("Ário" = "ário").
    O COLLATE NOCASE do SQLite só cobre ASCII; por isso a comparação é feita aqui (poucos projetos)."""
    key = name.casefold()
    rows: list[sqlite3.Row] = conn.execute("SELECT id, name, status FROM projects").fetchall()
    return next((row for row in rows if row["name"].casefold() == key), None)


def _project_for_work(conn: sqlite3.Connection, name: str | None, now: datetime) -> sqlite3.Row | None:
    """Projeto para receber trabalho novo. Não existe → cria (o rótulo digitado numa tarefa continua
    funcionando como antes). Arquivado → recusa. Roda dentro da transação do chamador."""
    if name is None:
        return None
    row = _find_project(conn, name)
    if row is None:
        conn.execute(
            "INSERT INTO projects (name, created_at, updated_at) VALUES (?, ?, ?)", (name, to_db(now), to_db(now))
        )
        row = _find_project(conn, name)
    if row is None:  # pragma: no cover - acabou de ser inserido
        raise RuntimeError("falha ao criar projeto")
    if row["status"] == ProjectStatus.ARCHIVED.value:
        raise ValidationFailedError(f"O projeto '{row['name']}' está arquivado. Reative-o antes de adicionar tarefas.")
    return row


class SqliteTaskRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def list(self, column: Column | None = None, project: str | None = None) -> list[Task]:
        clauses: list[str] = []
        params: list[str | int] = []
        if column is not None:
            clauses.append("column_name = ?")
            params.append(column.value)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._db.connect() as conn:
            if project is not None:
                found = _find_project(conn, project)
                if found is None:
                    return []
                clauses.append("project_id = ?")
                params.append(found["id"])
                where = f" WHERE {' AND '.join(clauses)}"
            rows = conn.execute(f"SELECT * FROM tasks{where}", params).fetchall()  # noqa: S608 - só cláusulas fixas
        return [_task(r) for r in rows]

    def get(self, task_id: int) -> Task:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"Tarefa {task_id} não encontrada.")
        return _task(row)

    # Limite WIP: a contagem de "Fazendo" e a gravação acontecem na MESMA transação BEGIN IMMEDIATE.
    # O SQLite serializa essas transações (entre threads e processos), então duas requisições
    # simultâneas nunca enxergam a mesma contagem e passam juntas do limite.
    # Só tarefas principais contam: subtarefas são o checklist de uma tarefa (ensure_wip_capacity).
    @staticmethod
    def _check_wip(conn: sqlite3.Connection, target: Column, wip_limit: int) -> None:
        if target is Column.DOING and wip_limit > 0:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM tasks WHERE column_name = ? AND parent_id IS NULL", (Column.DOING.value,)
            ).fetchone()
            ensure_wip_capacity(target, int(row["n"]), wip_limit)

    @staticmethod
    def _next_position(conn: sqlite3.Connection, column: Column) -> int:
        row = conn.execute(
            "SELECT COALESCE(MAX(position), 0) AS p FROM tasks WHERE column_name = ?", (column.value,)
        ).fetchone()
        return int(row["p"]) + 1

    @staticmethod
    def _parent(conn: sqlite3.Connection, parent_id: int) -> sqlite3.Row:
        row: sqlite3.Row | None = conn.execute(
            "SELECT id, parent_id, project_id, project FROM tasks WHERE id = ?", (parent_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Tarefa principal {parent_id} não encontrada.")
        if row["parent_id"] is not None:
            raise ValidationFailedError("Subtarefas têm um nível só: escolha a tarefa principal.")
        return row

    def add(self, draft: TaskDraft, now: datetime, wip_limit: int) -> Task:
        with self._db.transaction() as conn:
            if draft.parent_id is not None:
                parent = self._parent(conn, draft.parent_id)
                # A subtarefa é do projeto da tarefa principal (sempre o mesmo, para não misturar projetos).
                if draft.project is not None and (parent["project"] or "").casefold() != draft.project.casefold():
                    raise ValidationFailedError("A subtarefa é do mesmo projeto da tarefa principal.")
                if parent["project_id"] is not None:
                    _project_for_work(conn, parent["project"], now)  # recusa se o projeto foi arquivado
                project_id, project_name = parent["project_id"], parent["project"]
            else:
                self._check_wip(conn, draft.column, wip_limit)
                row = _project_for_work(conn, draft.project, now)
                project_id, project_name = (row["id"], row["name"]) if row else (None, None)
            cur = conn.execute(
                "INSERT INTO tasks (title, notes, column_name, priority, position, created_at, updated_at,"
                " completed_at, project, due_date, project_id, parent_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    draft.title,
                    draft.notes,
                    draft.column.value,
                    draft.priority.value,
                    self._next_position(conn, draft.column),
                    to_db(now),
                    to_db(now),
                    to_db(now) if draft.column is Column.DONE else None,
                    project_name,
                    draft.due_date.isoformat() if draft.due_date else None,
                    project_id,
                    draft.parent_id,
                ),
            )
            task_id = int(cur.lastrowid or 0)
        return self.get(task_id)

    def move(self, task_id: int, column: Column, now: datetime, wip_limit: int) -> Task:
        with self._db.transaction() as conn:
            row = conn.execute("SELECT column_name, parent_id FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if row is None:
                raise NotFoundError(f"Tarefa {task_id} não encontrada.")
            if row["column_name"] != column.value:
                if row["parent_id"] is None:
                    self._check_wip(conn, column, wip_limit)
                conn.execute(
                    "UPDATE tasks SET column_name = ?, position = ?, updated_at = ?, completed_at = ? WHERE id = ?",
                    (
                        column.value,
                        self._next_position(conn, column),
                        to_db(now),
                        to_db(now) if column is Column.DONE else None,
                        task_id,
                    ),
                )
        return self.get(task_id)

    def save_details(self, task: Task) -> Task:
        """Grava só os campos editáveis. Coluna e posição NÃO: elas só mudam por move(), que confere
        o limite WIP (senão uma edição lida antes de um "mover" poderia devolver a tarefa à coluna antiga).
        O projeto é resolvido pelo nome; mudar o projeto de uma tarefa principal leva as subtarefas junto."""
        with self._db.transaction() as conn:
            current = conn.execute("SELECT parent_id, project_id FROM tasks WHERE id = ?", (task.id,)).fetchone()
            if current is None:
                raise NotFoundError(f"Tarefa {task.id} não encontrada.")
            if current["parent_id"] is not None:
                parent = self._parent(conn, current["parent_id"])
                if (parent["project"] or "").casefold() != (task.project or "").casefold():
                    raise ValidationFailedError("A subtarefa é do mesmo projeto da tarefa principal.")
                project_id, project_name = parent["project_id"], parent["project"]
            else:
                kept = conn.execute("SELECT id, name FROM projects WHERE id = ?", (current["project_id"],)).fetchone()
                if kept is not None and task.project is not None and kept["name"].casefold() == task.project.casefold():
                    row = kept  # mesmo projeto: editar não depende de ele aceitar trabalho novo
                else:
                    row = _project_for_work(conn, task.project, task.updated_at)
                project_id, project_name = (row["id"], row["name"]) if row else (None, None)
            conn.execute(
                "UPDATE tasks SET title = ?, notes = ?, priority = ?, updated_at = ?, project = ?, due_date = ?,"
                " project_id = ? WHERE id = ?",
                (
                    task.title,
                    task.notes,
                    task.priority.value,
                    to_db(task.updated_at),
                    project_name,
                    task.due_date.isoformat() if task.due_date else None,
                    project_id,
                    task.id,
                ),
            )
            conn.execute(
                "UPDATE tasks SET project = ?, project_id = ? WHERE parent_id = ?", (project_name, project_id, task.id)
            )
        return self.get(task.id)

    def delete(self, task_id: int) -> None:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))  # subtarefas saem junto (ON DELETE CASCADE)

    def count(self, column: Column) -> int:
        with self._db.connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM tasks WHERE column_name = ?", (column.value,)).fetchone()
        return int(row["n"])


def _project(row: sqlite3.Row) -> Project:
    return Project(
        id=row["id"],
        name=row["name"],
        description=row["description"],
        objectives=row["objectives"],
        context=row["context"],
        status=ProjectStatus(row["status"]),
        repo_url=row["repo_url"],
        created_at=from_db_required(row["created_at"]),
        updated_at=from_db_required(row["updated_at"]),
    )


_DUPLICATE_PROJECT = "Já existe um projeto com esse nome."


class SqliteProjectRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def list(self, include_archived: bool = False) -> list[Project]:
        where = "" if include_archived else " WHERE status != 'archived'"
        with self._db.connect() as conn:
            rows = conn.execute(f"SELECT * FROM projects{where}").fetchall()  # noqa: S608 - cláusula fixa
        return [_project(r) for r in rows]

    def get(self, project_id: int) -> Project:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"Projeto {project_id} não encontrado.")
        return _project(row)

    def find(self, name: str) -> Project | None:
        with self._db.connect() as conn:
            row = _find_project(conn, name)
        return self.get(row["id"]) if row else None

    def create(self, draft: ProjectDraft, now: datetime) -> Project:
        with self._db.transaction() as conn:
            if _find_project(conn, draft.name) is not None:
                raise ValidationFailedError(_DUPLICATE_PROJECT)
            cur = conn.execute(
                "INSERT INTO projects (name, description, objectives, context, repo_url, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    draft.name,
                    draft.description,
                    draft.objectives,
                    draft.context,
                    draft.repo_url,
                    to_db(now),
                    to_db(now),
                ),
            )
            project_id = int(cur.lastrowid or 0)
        return self.get(project_id)

    def save(self, project: Project) -> Project:
        """Grava o projeto. Renomear atualiza, na mesma transação, o rótulo (coluna legada) das tarefas."""
        with self._db.transaction() as conn:
            clash = _find_project(conn, project.name)
            if clash is not None and clash["id"] != project.id:
                raise ValidationFailedError(_DUPLICATE_PROJECT)
            cur = conn.execute(
                "UPDATE projects SET name = ?, description = ?, objectives = ?, context = ?, status = ?,"
                " repo_url = ?, updated_at = ? WHERE id = ?",
                (
                    project.name,
                    project.description,
                    project.objectives,
                    project.context,
                    project.status.value,
                    project.repo_url,
                    to_db(project.updated_at),
                    project.id,
                ),
            )
            if cur.rowcount == 0:
                raise NotFoundError(f"Projeto {project.id} não encontrado.")
            conn.execute("UPDATE tasks SET project = ? WHERE project_id = ?", (project.name, project.id))
        return self.get(project.id)

    def progress(self, today: date) -> dict[int, Progress]:
        """Indicadores de todos os projetos em 3 consultas agregadas (barato mesmo com centenas de tarefas)."""
        with self._db.connect() as conn:
            ids = [int(r["id"]) for r in conn.execute("SELECT id FROM projects")]
            tasks = {
                r["project_id"]: r
                for r in conn.execute(
                    "SELECT project_id,"
                    " SUM(parent_id IS NULL) AS total,"
                    " SUM(parent_id IS NULL AND column_name = 'done') AS done,"
                    " SUM(parent_id IS NULL AND column_name = 'doing') AS doing,"
                    " SUM(parent_id IS NULL AND column_name != 'done' AND due_date < ?) AS overdue,"
                    " SUM(parent_id IS NOT NULL) AS sub_total,"
                    " SUM(parent_id IS NOT NULL AND column_name = 'done') AS sub_done"
                    " FROM tasks WHERE project_id IS NOT NULL GROUP BY project_id",
                    (today.isoformat(),),
                )
            }
            entries = {
                r["project_id"]: r
                for r in conn.execute(
                    "SELECT project_id, COUNT(*) AS n,"
                    " SUM(kind = 'milestone' AND status != 'dropped') AS ms_total,"
                    " SUM(kind = 'milestone' AND status = 'done') AS ms_done,"
                    " SUM(kind = 'issue' AND status IN ('open', 'active')) AS issues"
                    " FROM project_entries GROUP BY project_id"
                )
            }
            last = {
                r["project_id"]: r["at"]
                for r in conn.execute("SELECT project_id, MAX(at) AS at FROM project_activity GROUP BY project_id")
            }

        def n(row: sqlite3.Row | None, key: str) -> int:
            return int(row[key] or 0) if row is not None else 0

        return {
            pid: Progress(
                tasks_total=n(tasks.get(pid), "total"),
                tasks_done=n(tasks.get(pid), "done"),
                tasks_doing=n(tasks.get(pid), "doing"),
                tasks_overdue=n(tasks.get(pid), "overdue"),
                subtasks_total=n(tasks.get(pid), "sub_total"),
                subtasks_done=n(tasks.get(pid), "sub_done"),
                milestones_total=n(entries.get(pid), "ms_total"),
                milestones_done=n(entries.get(pid), "ms_done"),
                open_issues=n(entries.get(pid), "issues"),
                entries_total=n(entries.get(pid), "n"),
                last_activity_at=from_db(last.get(pid)),
            )
            for pid in ids
        }


def _entry(row: sqlite3.Row) -> Entry:
    return Entry(
        id=row["id"],
        project_id=row["project_id"],
        kind=EntryKind(row["kind"]),
        title=row["title"],
        body=row["body"],
        status=EntryStatus(row["status"]),
        url=row["url"],
        happens_on=date.fromisoformat(row["happens_on"]) if row["happens_on"] else None,
        parent_id=row["parent_id"],
        author=row["author"],
        created_at=from_db_required(row["created_at"]),
        updated_at=from_db_required(row["updated_at"]),
    )


class SqliteEntryRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def list(
        self,
        project_id: int,
        kinds: frozenset[EntryKind] | None = None,
        statuses: frozenset[EntryStatus] | None = None,
        limit: int = 200,
    ) -> list[Entry]:
        clauses = ["project_id = ?"]
        params: list[str | int] = [project_id]
        if kinds:
            clauses.append(f"kind IN ({', '.join('?' for _ in kinds)})")
            params.extend(sorted(k.value for k in kinds))
        if statuses:
            clauses.append(f"status IN ({', '.join('?' for _ in statuses)})")
            params.extend(sorted(s.value for s in statuses))
        params.append(max(1, min(limit, 500)))
        sql = f"SELECT * FROM project_entries WHERE {' AND '.join(clauses)} ORDER BY updated_at DESC, id DESC LIMIT ?"  # noqa: S608 - só placeholders
        with self._db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_entry(r) for r in rows]

    def get(self, entry_id: int) -> Entry:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM project_entries WHERE id = ?", (entry_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"Registro {entry_id} não encontrado.")
        return _entry(row)

    @staticmethod
    def _check(conn: sqlite3.Connection, project_id: int, parent_id: int | None, entry_id: int | None = None) -> None:
        project = conn.execute("SELECT name, status FROM projects WHERE id = ?", (project_id,)).fetchone()
        if project is None:
            raise NotFoundError(f"Projeto {project_id} não encontrado.")
        if project["status"] == ProjectStatus.ARCHIVED.value:
            raise ValidationFailedError(
                f"O projeto '{project['name']}' está arquivado. Reative-o antes de registrar algo."
            )
        if parent_id is None:
            return
        if parent_id == entry_id:
            raise ValidationFailedError("Um registro não pode ser pai dele mesmo.")
        parent = conn.execute("SELECT project_id FROM project_entries WHERE id = ?", (parent_id,)).fetchone()
        # Mesma mensagem para "não existe" e "é de outro projeto": um projeto não enxerga o outro.
        if parent is None or parent["project_id"] != project_id:
            raise ValidationFailedError(f"Registro {parent_id} não existe neste projeto.")

    def add(self, project_id: int, draft: EntryDraft, author: str, now: datetime) -> Entry:
        with self._db.transaction() as conn:
            self._check(conn, project_id, draft.parent_id)
            cur = conn.execute(
                "INSERT INTO project_entries (project_id, kind, title, body, status, url, happens_on, parent_id,"
                " author, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    project_id,
                    draft.kind.value,
                    draft.title,
                    draft.body,
                    draft.status.value,
                    draft.url,
                    draft.happens_on.isoformat() if draft.happens_on else None,
                    draft.parent_id,
                    author,
                    to_db(now),
                    to_db(now),
                ),
            )
            entry_id = int(cur.lastrowid or 0)
        return self.get(entry_id)

    def save(self, entry: Entry) -> Entry:
        with self._db.transaction() as conn:
            self._check(conn, entry.project_id, entry.parent_id, entry.id)
            cur = conn.execute(
                "UPDATE project_entries SET title = ?, body = ?, status = ?, url = ?, happens_on = ?, updated_at = ?"
                " WHERE id = ? AND project_id = ?",
                (
                    entry.title,
                    entry.body,
                    entry.status.value,
                    entry.url,
                    entry.happens_on.isoformat() if entry.happens_on else None,
                    to_db(entry.updated_at),
                    entry.id,
                    entry.project_id,
                ),
            )
            if cur.rowcount == 0:
                raise NotFoundError(f"Registro {entry.id} não encontrado.")
        return self.get(entry.id)

    def delete(self, entry_id: int) -> None:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM project_entries WHERE id = ?", (entry_id,))

    def counts(self, project_id: int) -> dict[EntryKind, int]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT kind, COUNT(*) AS n FROM project_entries WHERE project_id = ? GROUP BY kind", (project_id,)
            ).fetchall()
        out: dict[EntryKind, int] = {}
        for r in rows:
            try:
                out[EntryKind(r["kind"])] = int(r["n"])
            except ValueError:  # tipo de uma versão mais nova do Core: ignora em vez de quebrar
                continue
        return out


class SqliteActivityLog:
    KEEP_PER_PROJECT = 500  # o suficiente para "o que aconteceu"; não deixa o banco crescer sem fim

    def __init__(self, db: Database) -> None:
        self._db = db

    def record(self, project_id: int, at: datetime, actor: str, action: str, detail: str = "") -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO project_activity (project_id, at, actor, action, detail) VALUES (?, ?, ?, ?, ?)",
                (project_id, to_db(at), (actor or "?")[:60], action[:40], detail[:300]),
            )
            conn.execute(
                "DELETE FROM project_activity WHERE project_id = ? AND id <= (SELECT id FROM project_activity"
                " WHERE project_id = ? ORDER BY id DESC LIMIT 1 OFFSET ?)",
                (project_id, project_id, self.KEEP_PER_PROJECT),
            )

    def recent(self, project_id: int, limit: int) -> list[Activity]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM project_activity WHERE project_id = ? ORDER BY id DESC LIMIT ?",
                (project_id, max(1, min(limit, 200))),
            ).fetchall()
        return [
            Activity(
                id=r["id"],
                project_id=r["project_id"],
                at=from_db_required(r["at"]),
                actor=r["actor"],
                action=r["action"],
                detail=r["detail"],
            )
            for r in rows
        ]


def _user(row: sqlite3.Row) -> User:
    return User(
        id=row["id"],
        username=row["username"],
        password_hash=row["password_hash"],
        totp_secret=row["totp_secret"],
        totp_last_counter=row["totp_last_counter"],
        pin_hash=row["pin_hash"],
    )


class SqliteUserRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def get(self, user_id: int) -> User | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return _user(row) if row else None

    def get_by_username(self, username: str) -> User | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        return _user(row) if row else None

    def create(self, username: str, password_hash: str, now: datetime) -> User:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
                (username, password_hash, to_db(now)),
            )
            user_id = int(cur.lastrowid or 0)
        user = self.get(user_id)
        if user is None:  # pragma: no cover
            raise RuntimeError("falha ao criar usuário")
        return user

    def count(self) -> int:
        with self._db.connect() as conn:
            return int(conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"])

    def _update(self, user_id: int, column: str, value: object) -> None:
        allowed = {"password_hash", "totp_secret", "totp_last_counter", "pin_hash"}
        if column not in allowed:  # nome de coluna nunca vem do usuário, mas validamos mesmo assim
            raise ValueError(column)
        with self._db.transaction() as conn:
            conn.execute(f"UPDATE users SET {column} = ? WHERE id = ?", (value, user_id))  # noqa: S608

    def set_password(self, user_id: int, password_hash: str) -> None:
        self._update(user_id, "password_hash", password_hash)

    def set_totp(self, user_id: int, secret: str | None) -> None:
        self._update(user_id, "totp_secret", secret)
        if secret is None:
            self._update(user_id, "totp_last_counter", None)

    def set_totp_counter(self, user_id: int, counter: int) -> None:
        # Só avança (nunca volta): um contador antigo gravado por engano reabriria códigos usados.
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE users SET totp_last_counter = ? WHERE id = ?"
                " AND (totp_last_counter IS NULL OR totp_last_counter < ?)",
                (counter, user_id, counter),
            )

    def set_pin(self, user_id: int, pin_hash: str | None) -> None:
        self._update(user_id, "pin_hash", pin_hash)


class SqliteTotpChallengeStore:
    """Desafios do 2FA no SQLite. Tudo de attempt() roda numa transação BEGIN IMMEDIATE, que o
    SQLite serializa entre threads E entre processos: só uma requisição por vez passa por ali."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def create(self, key_hash: str, user_id: int, kiosk: bool, ip: str, expires_at: datetime, now: datetime) -> None:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM totp_challenges WHERE expires_at <= ?", (to_db(now),))
            conn.execute(
                "INSERT INTO totp_challenges (key_hash, user_id, kiosk, ip, expires_at) VALUES (?, ?, ?, ?, ?)",
                (key_hash, user_id, int(kiosk), ip[:64], to_db(expires_at)),
            )

    def attempt(
        self,
        key_hash: str,
        ip: str,
        now: datetime,
        max_attempts: int,
        check: Callable[[str, int | None], int | None],
    ) -> TotpAttempt:
        with self._db.transaction() as conn:
            row = conn.execute("SELECT * FROM totp_challenges WHERE key_hash = ?", (key_hash,)).fetchone()
            if row is None:
                return TotpAttempt(TotpOutcome.INVALID)
            if from_db_required(row["expires_at"]) <= now or row["ip"] != ip:
                # Expirado, ou o desafio apareceu vindo de outro IP (vazou?): destrói.
                conn.execute("DELETE FROM totp_challenges WHERE key_hash = ?", (key_hash,))
                return TotpAttempt(TotpOutcome.INVALID)
            urow = conn.execute("SELECT * FROM users WHERE id = ?", (row["user_id"],)).fetchone()
            user = _user(urow) if urow is not None else None
            if user is None or not user.totp_secret:
                conn.execute("DELETE FROM totp_challenges WHERE key_hash = ?", (key_hash,))
                return TotpAttempt(TotpOutcome.NO_TOTP, user)
            counter = check(user.totp_secret, user.totp_last_counter)
            advanced = False
            if counter is not None:
                # Contador monotônico: só um consumo de cada código passa, mesmo entre desafios.
                cur = conn.execute(
                    "UPDATE users SET totp_last_counter = ? WHERE id = ?"
                    " AND (totp_last_counter IS NULL OR totp_last_counter < ?)",
                    (counter, user.id, counter),
                )
                advanced = cur.rowcount == 1
            if not advanced:
                attempts = int(row["attempts"]) + 1
                if attempts >= max_attempts:
                    conn.execute("DELETE FROM totp_challenges WHERE key_hash = ?", (key_hash,))
                    return TotpAttempt(TotpOutcome.EXHAUSTED, user)
                conn.execute("UPDATE totp_challenges SET attempts = ? WHERE key_hash = ?", (attempts, key_hash))
                return TotpAttempt(TotpOutcome.WRONG_CODE, user)
            conn.execute("DELETE FROM totp_challenges WHERE key_hash = ?", (key_hash,))
            return TotpAttempt(TotpOutcome.OK, user, bool(row["kiosk"]))


def _session(row: sqlite3.Row) -> Session:
    return Session(
        id=row["id"],
        user_id=row["user_id"],
        kind=SessionKind(row["kind"]),
        created_at=from_db_required(row["created_at"]),
        expires_at=from_db_required(row["expires_at"]),
        last_seen_at=from_db_required(row["last_seen_at"]),
        last_activity_at=from_db_required(row["last_activity_at"]),
        locked=bool(row["locked"]),
        pin_failures=row["pin_failures"],
        ip=row["ip"],
        user_agent=row["user_agent"],
    )


class SqliteSessionRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def create(self, session: Session, token_hash: str) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO sessions (id, token_hash, user_id, kind, created_at, expires_at, last_seen_at,"
                " last_activity_at, locked, pin_failures, ip, user_agent)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    session.id,
                    token_hash,
                    session.user_id,
                    session.kind.value,
                    to_db(session.created_at),
                    to_db(session.expires_at),
                    to_db(session.last_seen_at),
                    to_db(session.last_activity_at),
                    int(session.locked),
                    session.pin_failures,
                    session.ip,
                    session.user_agent,
                ),
            )

    def get(self, session_id: str) -> Session | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return _session(row) if row else None

    def get_by_token_hash(self, token_hash: str) -> Session | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM sessions WHERE token_hash = ?", (token_hash,)).fetchone()
        return _session(row) if row else None

    def touch(self, session_id: str, last_seen_at: datetime, last_activity_at: datetime | None = None) -> None:
        with self._db.transaction() as conn:
            if last_activity_at is None:
                conn.execute("UPDATE sessions SET last_seen_at = ? WHERE id = ?", (to_db(last_seen_at), session_id))
            else:
                conn.execute(
                    "UPDATE sessions SET last_seen_at = ?, last_activity_at = ? WHERE id = ?",
                    (to_db(last_seen_at), to_db(last_activity_at), session_id),
                )

    def set_lock(self, session_id: str, locked: bool, pin_failures: int) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE sessions SET locked = ?, pin_failures = ? WHERE id = ?",
                (int(locked), pin_failures, session_id),
            )

    def delete(self, session_id: str) -> None:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))

    def delete_for_user(self, user_id: int) -> int:
        with self._db.transaction() as conn:
            return conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,)).rowcount

    def delete_expired(self, now: datetime) -> int:
        with self._db.transaction() as conn:
            return conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (to_db(now),)).rowcount

    def list_active(self, now: datetime) -> list[Session]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM sessions WHERE expires_at > ? ORDER BY created_at DESC", (to_db(now),)
            ).fetchall()
        return [_session(r) for r in rows]


def _token(row: sqlite3.Row) -> ApiToken:
    return ApiToken(
        id=row["id"],
        name=row["name"],
        scopes=frozenset(Scope(s) for s in row["scopes"].split(",") if s),
        created_at=from_db_required(row["created_at"]),
        expires_at=from_db(row["expires_at"]),
        last_used_at=from_db(row["last_used_at"]),
        revoked_at=from_db(row["revoked_at"]),
    )


class SqliteTokenRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def create(
        self, name: str, scopes: frozenset[Scope], token_hash: str, now: datetime, expires_at: datetime | None
    ) -> ApiToken:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO api_tokens (name, token_hash, scopes, created_at, expires_at) VALUES (?, ?, ?, ?, ?)",
                (name, token_hash, ",".join(sorted(s.value for s in scopes)), to_db(now), to_db(expires_at)),
            )
        token = self.get_by_name(name)
        if token is None:  # pragma: no cover
            raise RuntimeError("falha ao criar token")
        return token

    def get_by_hash(self, token_hash: str) -> ApiToken | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM api_tokens WHERE token_hash = ?", (token_hash,)).fetchone()
        return _token(row) if row else None

    def get_by_name(self, name: str) -> ApiToken | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM api_tokens WHERE name = ? AND revoked_at IS NULL", (name,)).fetchone()
        return _token(row) if row else None

    def touch(self, token_id: int, now: datetime) -> None:
        with self._db.transaction() as conn:
            conn.execute("UPDATE api_tokens SET last_used_at = ? WHERE id = ?", (to_db(now), token_id))

    def revoke(self, name: str, now: datetime) -> bool:
        with self._db.transaction() as conn:
            # Renomeia o token revogado para liberar o nome sem apagar o histórico.
            cur = conn.execute(
                "UPDATE api_tokens SET revoked_at = ?, name = name || '#revogado-' || id"
                " WHERE name = ? AND revoked_at IS NULL",
                (to_db(now), name),
            )
            return cur.rowcount > 0

    def list(self) -> list[ApiToken]:
        with self._db.connect() as conn:
            rows = conn.execute("SELECT * FROM api_tokens ORDER BY created_at DESC").fetchall()
        return [_token(r) for r in rows]


class SqliteAuditLog:
    def __init__(self, db: Database, keep: int = 5000) -> None:
        self._db = db
        self._keep = keep

    def record(self, event: str, at: datetime, ip: str | None = None, detail: str = "") -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO audit_log (at, event, ip, detail) VALUES (?, ?, ?, ?)",
                (to_db(at), event, ip, detail[:500]),
            )
            conn.execute("DELETE FROM audit_log WHERE id <= (SELECT MAX(id) FROM audit_log) - ?", (self._keep,))

    def recent(self, limit: int) -> list[AuditEntry]:
        with self._db.connect() as conn:
            rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [_audit(r) for r in rows]

    def after(self, entry_id: int, limit: int) -> list[AuditEntry]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_log WHERE id > ? ORDER BY id LIMIT ?", (entry_id, limit)
            ).fetchall()
        return [_audit(r) for r in rows]

    def last_id(self) -> int:
        with self._db.connect() as conn:
            row = conn.execute("SELECT COALESCE(MAX(id), 0) AS m FROM audit_log").fetchone()
        return int(row["m"])

    def consultar(self, filtro: FiltroAuditoria) -> list[AuditEntry]:
        onde: list[str] = []
        args: list[object] = []
        if filtro.evento:
            onde.append("event LIKE ? ESCAPE '\\'")
            args.append(like_literal(filtro.evento) + "%")
        if filtro.texto:
            onde.append("(detail LIKE ? ESCAPE '\\' OR COALESCE(ip, '') LIKE ? ESCAPE '\\')")
            padrao = "%" + like_literal(filtro.texto) + "%"
            args += [padrao, padrao]
        if filtro.desde is not None:
            onde.append("at >= ?")
            args.append(to_db(filtro.desde))
        if filtro.ate is not None:
            onde.append("at <= ?")
            args.append(to_db(filtro.ate))
        if filtro.antes_de is not None:
            onde.append("id < ?")
            args.append(filtro.antes_de)
        where = (" WHERE " + " AND ".join(onde)) if onde else ""
        with self._db.connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM audit_log{where} ORDER BY id DESC LIMIT ?",  # noqa: S608 (só trechos fixos)
                (*args, filtro.limite),
            ).fetchall()
        return [_audit(r) for r in rows]

    def eventos(self) -> list[str]:
        with self._db.connect() as conn:
            rows = conn.execute("SELECT DISTINCT event FROM audit_log ORDER BY event").fetchall()
        return [r["event"] for r in rows]


def _audit(r: sqlite3.Row) -> AuditEntry:
    return AuditEntry(at=from_db_required(r["at"]), event=r["event"], ip=r["ip"], detail=r["detail"], id=r["id"])


class SqliteNotificationStore:
    OUTBOX_MAX = 100  # sem internet por dias: guarda os 100 avisos mais recentes

    def __init__(self, db: Database) -> None:
        self._db = db

    def load_alerts(self) -> dict[str, TrackedAlert]:
        with self._db.connect() as conn:
            rows = conn.execute("SELECT * FROM notify_alerts").fetchall()
        return {
            r["key"]: TrackedAlert(
                key=r["key"],
                name=r["name"],
                severity=AlertSeverity.parse(r["severity"]),
                summary=r["summary"],
                node=r["node"],
                first_seen=from_db_required(r["first_seen"]),
                missing_since=from_db(r["missing_since"]),
                notified=bool(r["notified"]),
            )
            for r in rows
        }

    def save_alerts(self, alerts: dict[str, TrackedAlert]) -> None:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM notify_alerts")
            conn.executemany(
                "INSERT INTO notify_alerts (key, name, severity, summary, node, first_seen, missing_since, notified)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        a.key[:200],
                        a.name[:100],
                        a.severity.value,
                        a.summary[:300],
                        a.node[:40] if a.node else None,
                        to_db(a.first_seen),
                        to_db(a.missing_since) if a.missing_since else None,
                        int(a.notified),
                    )
                    for a in alerts.values()
                ],
            )

    def enqueue(self, text: str, at: datetime) -> None:
        with self._db.transaction() as conn:
            conn.execute("INSERT INTO notify_outbox (created_at, text) VALUES (?, ?)", (to_db(at), text[:4096]))
            conn.execute(
                "DELETE FROM notify_outbox WHERE id <= (SELECT MAX(id) FROM notify_outbox) - ?", (self.OUTBOX_MAX,)
            )

    def outbox(self, limit: int) -> list[OutboxItem]:
        with self._db.connect() as conn:
            rows = conn.execute("SELECT * FROM notify_outbox ORDER BY id LIMIT ?", (limit,)).fetchall()
        return [OutboxItem(r["id"], from_db_required(r["created_at"]), r["text"]) for r in rows]

    def remove(self, item_id: int) -> None:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM notify_outbox WHERE id = ?", (item_id,))

    def get(self, key: str) -> str | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT value FROM notify_state WHERE key = ?", (key,)).fetchone()
        return None if row is None else str(row["value"])

    def put(self, key: str, value: str | None) -> None:
        with self._db.transaction() as conn:
            if value is None:
                conn.execute("DELETE FROM notify_state WHERE key = ?", (key,))
            else:
                conn.execute(
                    "INSERT INTO notify_state (key, value) VALUES (?, ?)"
                    " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, value[:200]),
                )


# =====================================================================
# Repositórios para Autorregeneração
# =====================================================================


def _incidente(row: sqlite3.Row) -> Incidente:
    return Incidente(
        incidente_id=row["incidente_id"],
        timestamp=row["timestamp"],
        fonte=row["fonte"],
        sintomas=json.loads(row["sintomas"]),
        severidade=row["severidade"],
        contexto_sanitizado=json.loads(row["contexto_sanitizado"]),
        status=row["status"],
        contador_reproducao=row["contador_reproducao"],
        contador_correcao=row["contador_correcao"],
        contador_revisao=row["contador_revisao"],
        contador_deploy=row["contador_deploy"],
        contador_recovery=row["contador_recovery"],
        criado_em=row["criado_em"],
        atualizado_em=row["atualizado_em"],
    )


def _diagnostico(row: sqlite3.Row) -> Diagnostico:
    return Diagnostico(
        incidente_id=row["incidente_id"],
        tipo=row["tipo"],
        componente_afetado=row["componente_afetado"],
        hipotesa_raiz=row["hipotesa_raiz"],
        reproduzivel=bool(row["reproduzivel"]),
        prioridade=row["prioridade"],
        tags=json.loads(row["tags"]),
        classificador_id=row["classificador_id"],
        confianca=row["confianca"],
        alternativas_consideradas=json.loads(row["alternativas_consideradas"]),
        criado_em=row["criado_em"],
    )


def _reproducao(row: sqlite3.Row) -> Reproducao:
    return Reproducao(
        incidente_id=row["incidente_id"],
        sucesso=bool(row["sucesso"]),
        passos=json.loads(row["passos"]),
        ambiente_isolado_id=row["ambiente_isolado_id"],
        logs=json.loads(row["logs"]),
        artefatos=json.loads(row["artefatos"]),
        erro=row["erro"],
        tentativa=row["tentativa"],
        criado_em=row["criado_em"],
    )


def _correcao(row: sqlite3.Row) -> CorrecaoCandidata:
    return CorrecaoCandidata(
        incidente_id=row["incidente_id"],
        diff=row["diff"],
        arquivos_afetados=json.loads(row["arquivos_afetados"]),
        testes_regressao=json.loads(row["testes_regressao"]),
        hipoteses_correcao=row["hipoteses_correcao"],
        hash_versao_testada=row["hash_versao_testada"],
        autor_id=row["autor_id"],
        branch_manutencao=row["branch_manutencao"],
        status=row["status"],
        criado_em=row["criado_em"],
        atualizado_em=row["atualizado_em"],
    )


def _resultado_testes(row: sqlite3.Row) -> ResultadoTestes:
    return ResultadoTestes(
        correcao_id=row["correcao_id"],
        passou=bool(row["passou"]),
        relatorio=json.loads(row["relatorio"]),
        cobertura=json.loads(row["cobertura"]),
        metricas=json.loads(row["metricas"]),
        hash_versao_testada=row["hash_versao_testada"],
        duracao_segundos=row["duracao_segundos"],
        criado_em=row["criado_em"],
    )


def _revisao(row: sqlite3.Row) -> Revisao:
    return Revisao(
        correcao_id=row["correcao_id"],
        aprovada=bool(row["aprovada"]),
        revisor_id=row["revisor_id"],
        comentarios=json.loads(row["comentarios"]),
        riscos_identificados=json.loads(row["riscos_identificados"]),
        checklist=json.loads(row["checklist"]),
        timestamp=row["timestamp"],
    )


def _aprovacao(row: sqlite3.Row) -> Aprovacao:
    return Aprovacao(
        correcao_id=row["correcao_id"],
        hash_versao_aprovada=row["hash_versao_aprovada"],
        aprovador_id=row["aprovador_id"],
        timestamp=row["timestamp"],
        escopo_aprovado=json.loads(row["escopo_aprovado"]),
        expiracao=row["expiracao"],
        assinatura=row["assinatura"],
        sessao_id=row["sessao_id"],
        status=row["status"],
        criado_em=row["criado_em"],
    )


def _aplicacao(row: sqlite3.Row) -> Aplicacao:
    return Aplicacao(
        correcao_id=row["correcao_id"],
        aprovacao_id=row["aprovacao_id"],
        sucesso=bool(row["sucesso"]),
        versao_anterior_hash=row["versao_anterior_hash"],
        versao_nova_hash=row["versao_nova_hash"],
        tempo_deploy_segundos=row["tempo_deploy_segundos"],
        rollback_automatico=bool(row["rollback_automatico"]),
        saude_pos_deploy=json.loads(row["saude_pos_deploy"]),
        steps=json.loads(row["steps"]),
        erro=row["erro"],
        criado_em=row["criado_em"],
        concluido_em=row["concluido_em"],
    )


def _verificacao(row: sqlite3.Row) -> Verificacao:
    return Verificacao(
        aplicacao_id=row["aplicacao_id"],
        saudavel=bool(row["saudavel"]),
        metricas=json.loads(row["metricas"]),
        anomalias=json.loads(row["anomalias"]),
        janela_inicio=row["janela_inicio"],
        janela_fim=row["janela_fim"],
        acao=row["acao"],
        criado_em=row["criado_em"],
    )


def _recuperacao(row: sqlite3.Row) -> Recuperacao:
    return Recuperacao(
        incidente_id=row["incidente_id"],
        cenario=row["cenario"],
        acao=row["acao"],
        sucesso=bool(row["sucesso"]),
        evidencias=json.loads(row["evidencias"]),
        tempo_decorrido_segundos=row["tempo_decorrido_segundos"],
        versao_restaurada_hash=row["versao_restaurada_hash"],
        contador=row["contador"],
        criado_em=row["criado_em"],
    )


class SqliteIncidenteRepository:
    """Repositório de incidentes da autorregeneração."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def criar(self, incidente: Incidente) -> Incidente:
        with self._db.transaction() as conn:
            conn.execute(
                """INSERT INTO incidentes
                   (incidente_id, timestamp, fonte, sintomas, severidade, contexto_sanitizado,
                    status, contador_reproducao, contador_correcao, contador_revisao,
                    contador_deploy, contador_recovery, criado_em, atualizado_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    incidente.incidente_id,
                    incidente.timestamp,
                    incidente.fonte,
                    json.dumps(incidente.sintomas),
                    incidente.severidade,
                    json.dumps(incidente.contexto_sanitizado),
                    incidente.status,
                    incidente.contador_reproducao,
                    incidente.contador_correcao,
                    incidente.contador_revisao,
                    incidente.contador_deploy,
                    incidente.contador_recovery,
                    incidente.criado_em,
                    incidente.atualizado_em,
                ),
            )
        return incidente

    def obter(self, incidente_id: str) -> Incidente | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM incidentes WHERE incidente_id = ?", (incidente_id,)).fetchone()
        return _incidente(row) if row else None

    def atualizar(self, incidente: Incidente) -> Incidente:
        with self._db.transaction() as conn:
            conn.execute(
                """UPDATE incidentes SET
                   status = ?, contador_reproducao = ?, contador_correcao = ?,
                   contador_revisao = ?, contador_deploy = ?, contador_recovery = ?,
                   atualizado_em = ?
                   WHERE incidente_id = ?""",
                (
                    incidente.status,
                    incidente.contador_reproducao,
                    incidente.contador_correcao,
                    incidente.contador_revisao,
                    incidente.contador_deploy,
                    incidente.contador_recovery,
                    incidente.atualizado_em,
                    incidente.incidente_id,
                ),
            )
        return incidente

    def listar(self, status: str | None = None, limite: int = 100) -> list[Incidente]:
        with self._db.connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM incidentes WHERE status = ? ORDER BY criado_em DESC LIMIT ?",
                    (status, limite),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM incidentes ORDER BY criado_em DESC LIMIT ?", (limite,)).fetchall()
        return [_incidente(r) for r in rows]


class SqliteDiagnosticoRepository:
    """Repositório de diagnósticos."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def criar(self, diagnostico: Diagnostico) -> Diagnostico:
        with self._db.transaction() as conn:
            conn.execute(
                """INSERT INTO diagnosticos
                   (incidente_id, tipo, componente_afetado, hipotesa_raiz, reproduzivel,
                    prioridade, tags, classificador_id, confianca, alternativas_consideradas, criado_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    diagnostico.incidente_id,
                    diagnostico.tipo,
                    diagnostico.componente_afetado,
                    diagnostico.hipotesa_raiz,
                    int(diagnostico.reproduzivel),
                    diagnostico.prioridade,
                    json.dumps(diagnostico.tags),
                    diagnostico.classificador_id,
                    diagnostico.confianca,
                    json.dumps(diagnostico.alternativas_consideradas),
                    diagnostico.criado_em,
                ),
            )
        return diagnostico

    def obter_por_incidente(self, incidente_id: str) -> Diagnostico | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM diagnosticos WHERE incidente_id = ?", (incidente_id,)).fetchone()
        return _diagnostico(row) if row else None


class SqliteReproducaoRepository:
    """Repositório de reproduções."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def criar(self, reproducao: Reproducao) -> Reproducao:
        with self._db.transaction() as conn:
            conn.execute(
                """INSERT INTO reproducoes
                   (incidente_id, sucesso, passos, ambiente_isolado_id, logs, artefatos, erro, tentativa, criado_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    reproducao.incidente_id,
                    int(reproducao.sucesso),
                    json.dumps(reproducao.passos),
                    reproducao.ambiente_isolado_id,
                    json.dumps(reproducao.logs),
                    json.dumps(reproducao.artefatos),
                    reproducao.erro,
                    reproducao.tentativa,
                    reproducao.criado_em,
                ),
            )
        return reproducao

    def listar_por_incidente(self, incidente_id: str) -> list[Reproducao]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM reproducoes WHERE incidente_id = ? ORDER BY tentativa",
                (incidente_id,),
            ).fetchall()
        return [_reproducao(r) for r in rows]


class SqliteCorrecaoRepository:
    """Repositório de correções candidatas."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def criar(self, correcao: CorrecaoCandidata) -> CorrecaoCandidata:
        with self._db.transaction() as conn:
            conn.execute(
                """INSERT INTO correcoes_candidatas
                   (incidente_id, diff, arquivos_afetados, testes_regressao, hipoteses_correcao,
                    hash_versao_testada, autor_id, branch_manutencao, status, criado_em, atualizado_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    correcao.incidente_id,
                    correcao.diff,
                    json.dumps(correcao.arquivos_afetados),
                    json.dumps(correcao.testes_regressao),
                    correcao.hipoteses_correcao,
                    correcao.hash_versao_testada,
                    correcao.autor_id,
                    correcao.branch_manutencao,
                    correcao.status,
                    correcao.criado_em,
                    correcao.atualizado_em,
                ),
            )
        # O ID é gerado pelo banco (AUTOINCREMENT)
        # Retorna a correcao com o ID (precisaria buscar, mas por simplicidade retorna sem ID)
        return correcao

    def obter(self, correcao_id: int) -> CorrecaoCandidata | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM correcoes_candidatas WHERE id = ?", (correcao_id,)).fetchone()
        return _correcao(row) if row else None

    def obter_por_hash(self, hash_versao: str) -> CorrecaoCandidata | None:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM correcoes_candidatas WHERE hash_versao_testada = ?",
                (hash_versao,),
            ).fetchone()
        return _correcao(row) if row else None

    def atualizar_status(self, correcao_id: int, status: str) -> CorrecaoCandidata | None:
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE correcoes_candidatas SET status = ?, atualizado_em = ? WHERE id = ?",
                (status, now_iso(), correcao_id),
            )
            row = conn.execute("SELECT * FROM correcoes_candidatas WHERE id = ?", (correcao_id,)).fetchone()
        return _correcao(row) if row else None

    def listar_por_incidente(self, incidente_id: str) -> list[CorrecaoCandidata]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM correcoes_candidatas WHERE incidente_id = ? ORDER BY criado_em DESC",
                (incidente_id,),
            ).fetchall()
        return [_correcao(r) for r in rows]


class SqliteResultadoTestesRepository:
    """Repositório de resultados de testes."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def criar(self, resultado: ResultadoTestes) -> ResultadoTestes:
        with self._db.transaction() as conn:
            conn.execute(
                """INSERT INTO resultados_testes
                   (correcao_id, passou, relatorio, cobertura, metricas,
                    hash_versao_testada, duracao_segundos, criado_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    resultado.correcao_id,
                    int(resultado.passou),
                    json.dumps(resultado.relatorio),
                    json.dumps(resultado.cobertura),
                    json.dumps(resultado.metricas),
                    resultado.hash_versao_testada,
                    resultado.duracao_segundos,
                    resultado.criado_em,
                ),
            )
        return resultado

    def obter_por_correcao(self, correcao_id: int) -> list[ResultadoTestes]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM resultados_testes WHERE correcao_id = ? ORDER BY criado_em DESC",
                (correcao_id,),
            ).fetchall()
        return [_resultado_testes(r) for r in rows]


class SqliteRevisaoRepository:
    """Repositório de revisões."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def criar(self, revisao: Revisao) -> Revisao:
        with self._db.transaction() as conn:
            conn.execute(
                """INSERT INTO revisoes
                   (correcao_id, aprovada, revisor_id, comentarios, riscos_identificados, checklist, timestamp)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    revisao.correcao_id,
                    int(revisao.aprovada),
                    revisao.revisor_id,
                    json.dumps(revisao.comentarios),
                    json.dumps(revisao.riscos_identificados),
                    json.dumps(revisao.checklist),
                    revisao.timestamp,
                ),
            )
        return revisao

    def obter_por_correcao(self, correcao_id: int) -> list[Revisao]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM revisoes WHERE correcao_id = ? ORDER BY timestamp DESC",
                (correcao_id,),
            ).fetchall()
        return [_revisao(r) for r in rows]


class SqliteAprovacaoRepository:
    """Repositório de aprovações."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def criar(self, aprovacao: Aprovacao) -> Aprovacao:
        with self._db.transaction() as conn:
            conn.execute(
                """INSERT INTO aprovacoes
                   (correcao_id, hash_versao_aprovada, aprovador_id, timestamp, escopo_aprovado,
                    expiracao, assinatura, sessao_id, status, criado_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    aprovacao.correcao_id,
                    aprovacao.hash_versao_aprovada,
                    aprovacao.aprovador_id,
                    aprovacao.timestamp,
                    json.dumps(aprovacao.escopo_aprovado),
                    aprovacao.expiracao,
                    aprovacao.assinatura,
                    aprovacao.sessao_id,
                    aprovacao.status,
                    aprovacao.criado_em,
                ),
            )
        return aprovacao

    def obter_por_correcao(self, correcao_id: int) -> list[Aprovacao]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM aprovacoes WHERE correcao_id = ? ORDER BY criado_em DESC",
                (correcao_id,),
            ).fetchall()
        return [_aprovacao(r) for r in rows]

    def obter_por_hash(self, hash_versao: str) -> Aprovacao | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM aprovacoes WHERE hash_versao_aprovada = ?", (hash_versao,)).fetchone()
        return _aprovacao(row) if row else None

    def atualizar_status(self, aprovacao_id: int, status: str) -> Aprovacao | None:
        with self._db.transaction() as conn:
            conn.execute("UPDATE aprovacoes SET status = ? WHERE id = ?", (status, aprovacao_id))
            row = conn.execute("SELECT * FROM aprovacoes WHERE id = ?", (aprovacao_id,)).fetchone()
        return _aprovacao(row) if row else None


class SqliteAplicacaoRepository:
    """Repositório de aplicações (deploy)."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def criar(self, aplicacao: Aplicacao) -> Aplicacao:
        with self._db.transaction() as conn:
            conn.execute(
                """INSERT INTO aplicacoes
                   (correcao_id, aprovacao_id, sucesso, versao_anterior_hash, versao_nova_hash,
                    tempo_deploy_segundos, rollback_automatico, saude_pos_deploy, steps, erro, criado_em, concluido_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    aplicacao.correcao_id,
                    aplicacao.aprovacao_id,
                    int(aplicacao.sucesso),
                    aplicacao.versao_anterior_hash,
                    aplicacao.versao_nova_hash,
                    aplicacao.tempo_deploy_segundos,
                    int(aplicacao.rollback_automatico),
                    json.dumps(aplicacao.saude_pos_deploy),
                    json.dumps(aplicacao.steps),
                    aplicacao.erro,
                    aplicacao.criado_em,
                    aplicacao.concluido_em,
                ),
            )
        return aplicacao

    def obter(self, aplicacao_id: int) -> Aplicacao | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM aplicacoes WHERE id = ?", (aplicacao_id,)).fetchone()
        return _aplicacao(row) if row else None

    def listar_por_correcao(self, correcao_id: int) -> list[Aplicacao]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM aplicacoes WHERE correcao_id = ? ORDER BY criado_em DESC",
                (correcao_id,),
            ).fetchall()
        return [_aplicacao(r) for r in rows]


class SqliteVerificacaoRepository:
    """Repositório de verificações pós-deploy."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def criar(self, verificacao: Verificacao) -> Verificacao:
        with self._db.transaction() as conn:
            conn.execute(
                """INSERT INTO verificacoes
                   (aplicacao_id, saudavel, metricas, anomalias, janela_inicio, janela_fim, acao, criado_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    verificacao.aplicacao_id,
                    int(verificacao.saudavel),
                    json.dumps(verificacao.metricas),
                    json.dumps(verificacao.anomalias),
                    verificacao.janela_inicio,
                    verificacao.janela_fim,
                    verificacao.acao,
                    verificacao.criado_em,
                ),
            )
        return verificacao

    def obter_por_aplicacao(self, aplicacao_id: int) -> list[Verificacao]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM verificacoes WHERE aplicacao_id = ? ORDER BY criado_em DESC",
                (aplicacao_id,),
            ).fetchall()
        return [_verificacao(r) for r in rows]


class SqliteRecuperacaoRepository:
    """Repositório de recuperações."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def criar(self, recuperacao: Recuperacao) -> Recuperacao:
        with self._db.transaction() as conn:
            conn.execute(
                """INSERT INTO recuperacoes
                   (incidente_id, cenario, acao, sucesso, evidencias, tempo_decorrido_segundos,
                    versao_restaurada_hash, contador, criado_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    recuperacao.incidente_id,
                    recuperacao.cenario,
                    recuperacao.acao,
                    int(recuperacao.sucesso),
                    json.dumps(recuperacao.evidencias),
                    recuperacao.tempo_decorrido_segundos,
                    recuperacao.versao_restaurada_hash,
                    recuperacao.contador,
                    recuperacao.criado_em,
                ),
            )
        return recuperacao

    def listar_por_incidente(self, incidente_id: str) -> list[Recuperacao]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM recuperacoes WHERE incidente_id = ? ORDER BY contador",
                (incidente_id,),
            ).fetchall()
        return [_recuperacao(r) for r in rows]

    def obter_ultima(self, incidente_id: str) -> Recuperacao | None:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM recuperacoes WHERE incidente_id = ? ORDER BY contador DESC LIMIT 1",
                (incidente_id,),
            ).fetchone()
        return _recuperacao(row) if row else None


# =====================================================================
# Repositórios para NEXO
# =====================================================================


def _alternativa(row: sqlite3.Row) -> Alternative:
    return Alternative(
        alternativa_id=row["alternativa_id"],
        mission_id=row["mission_id"],
        parent_alternativa_id=row["parent_alternativa_id"],
        title=row["title"],
        proposal=row["proposal"],
        assumptions=json.loads(row["assumptions"]),
        risks=json.loads(row["risks"]),
        expected_benefits=json.loads(row["expected_benefits"]),
        state=row["state"],
        discard_reason=row["discard_reason"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        revision=row["revision"],
    )


def _hypothesis(row: sqlite3.Row) -> Hypothesis:
    return Hypothesis(
        hypothesis_id=row["hypothesis_id"],
        mission_id=row["mission_id"],
        alternative_id=row["alternative_id"],
        text=row["text"],
        classification=row["classification"],
        origin=row["origin"],
        evidence_ids=json.loads(row["evidence_ids"]),
        validation_condition=row["validation_condition"],
        verification_state=row["verification_state"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        revision=row["revision"],
    )


def _task_nexo(row: sqlite3.Row) -> TaskNexo:
    return TaskNexo(
        id=row["id"],
        mission_id=row["mission_id"],
        alternative_id=row["alternative_id"],
        title=row["title"],
        description=row["description"],
        priority=row["priority"],
        state=row["state"],
        dependencies=json.loads(row["dependencies"]),
        completion_criterion=row["completion_criterion"],
        blocked_reason=row["blocked_reason"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        revision=row["revision"],
    )


def _experiment(row: sqlite3.Row) -> Experiment:
    return Experiment(
        experimento_id=row["experimento_id"],
        alternative_id=row["alternative_id"],
        hypothesis_id=row["hypothesis_id"],
        question=row["question"],
        procedure=row["procedure"],
        preconditions=json.loads(row["preconditions"]),
        approval_criterion=row["approval_criterion"],
        state=row["state"],
        result=row["result"],
        evidence_ids=json.loads(row["evidence_ids"]),
        result_origin=row["result_origin"],
        executed_by=row["executed_by"],
        executed_at=row["executed_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        revision=row["revision"],
    )


def _evidence(row: sqlite3.Row) -> Evidence:
    return Evidence(
        evidencia_id=row["evidencia_id"],
        type=row["type"],
        content=row["content"],
        origin=row["origin"],
        recorded_at=row["recorded_at"],
        verification_method=row["verification_method"],
        experimento_id=row["experimento_id"],
        checksum=row["checksum"],
    )


def _retrospect(row: sqlite3.Row) -> RetrospectPoint:
    return RetrospectPoint(
        mission_id=row["mission_id"],
        objective=row["objective"],
        current_path=row["current_path"],
        last_decision=row["last_decision"],
        completed_tasks=json.loads(row["completed_tasks"]),
        pending_items=json.loads(row["pending_items"]),
        blocking_items=json.loads(row["blocking_items"]),
        unverified_hypotheses=json.loads(row["unverified_hypotheses"]),
        next_action=row["next_action"],
        generated_at=row["generated_at"],
    )


def _capsule(row: sqlite3.Row) -> CapsuleManifest:
    return CapsuleManifest(
        capsula_id=row["capsula_id"],
        format_version=row["format_version"],
        exported_at=row["exported_at"],
        counts=json.loads(row["counts"]),
        entities=json.loads(row["entities"]),
        retrospect_point=json.loads(row["retrospect_point"]) if row["retrospect_point"] else None,
        artifact_references=json.loads(row["artifact_references"]),
        external_references=json.loads(row["external_references"]),
        checksum=row["checksum"],
        criado_em=row["criado_em"],
    )


def _decision_nexo(row: sqlite3.Row) -> DecisionNexo:
    return DecisionNexo(
        decisao_id=row["decisao_id"],
        mission_id=row["mission_id"],
        context=row["context"],
        alternatives_considered=json.loads(row["alternatives_considered"]),
        chosen_alternative_id=row["chosen_alternative_id"],
        justification=row["justification"],
        evidence_ids=json.loads(row["evidence_ids"]),
        revisit_conditions=json.loads(row["revisit_conditions"]),
        decided_at=row["decided_at"],
        revision=row["revision"],
    )


class SqliteAlternativeRepository:
    """Repositório de alternativas NEXO."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def criar(self, alt: Alternative) -> Alternative:
        with self._db.transaction() as conn:
            conn.execute(
                """INSERT INTO alternativas
                   (alternativa_id, mission_id, parent_alternativa_id, title, proposal,
                    assumptions, risks, expected_benefits, state, discard_reason,
                    created_at, updated_at, revision)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    alt.alternativa_id,
                    alt.mission_id,
                    alt.parent_alternativa_id,
                    alt.title,
                    alt.proposal,
                    json.dumps(alt.assumptions),
                    json.dumps(alt.risks),
                    json.dumps(alt.expected_benefits),
                    alt.state,
                    alt.discard_reason,
                    alt.created_at,
                    alt.updated_at,
                    alt.revision,
                ),
            )
        return alt

    def obter(self, alternativa_id: str) -> Alternative | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM alternativas WHERE alternativa_id = ?", (alternativa_id,)).fetchone()
        return _alternativa(row) if row else None

    def listar_por_missao(self, mission_id: str) -> list[Alternative]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM alternativas WHERE mission_id = ? ORDER BY created_at",
                (mission_id,),
            ).fetchall()
        return [_alternativa(r) for r in rows]

    def atualizar(self, alt: Alternative) -> Alternative:
        with self._db.transaction() as conn:
            conn.execute(
                """UPDATE alternativas SET
                   title = ?, proposal = ?, assumptions = ?, risks = ?, expected_benefits = ?,
                   state = ?, discard_reason = ?, updated_at = ?, revision = ?
                   WHERE alternativa_id = ?""",
                (
                    alt.title,
                    alt.proposal,
                    json.dumps(alt.assumptions),
                    json.dumps(alt.risks),
                    json.dumps(alt.expected_benefits),
                    alt.state,
                    alt.discard_reason,
                    alt.updated_at,
                    alt.revision,
                    alt.alternativa_id,
                ),
            )
        return alt


class SqliteHypothesisRepository:
    """Repositório de hipóteses NEXO."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def criar(self, hyp: Hypothesis) -> Hypothesis:
        with self._db.transaction() as conn:
            conn.execute(
                """INSERT INTO hypotheses
                   (hypothesis_id, mission_id, alternative_id, text, classification,
                    origin, evidence_ids, validation_condition, verification_state,
                    created_at, updated_at, revision)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    hyp.hypothesis_id,
                    hyp.mission_id,
                    hyp.alternative_id,
                    hyp.text,
                    hyp.classification,
                    hyp.origin,
                    json.dumps(hyp.evidence_ids),
                    hyp.validation_condition,
                    hyp.verification_state,
                    hyp.created_at,
                    hyp.updated_at,
                    hyp.revision,
                ),
            )
        return hyp

    def obter(self, hypothesis_id: str) -> Hypothesis | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM hypotheses WHERE hypothesis_id = ?", (hypothesis_id,)).fetchone()
        return _hypothesis(row) if row else None

    def listar_por_alternativa(self, alternative_id: str) -> list[Hypothesis]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM hypotheses WHERE alternative_id = ? ORDER BY created_at",
                (alternative_id,),
            ).fetchall()
        return [_hypothesis(r) for r in rows]

    def atualizar(self, hyp: Hypothesis) -> Hypothesis:
        with self._db.transaction() as conn:
            conn.execute(
                """UPDATE hypotheses SET
                   text = ?, classification = ?, origin = ?, evidence_ids = ?,
                   validation_condition = ?, verification_state = ?, updated_at = ?, revision = ?
                   WHERE hypothesis_id = ?""",
                (
                    hyp.text,
                    hyp.classification,
                    hyp.origin,
                    json.dumps(hyp.evidence_ids),
                    hyp.validation_condition,
                    hyp.verification_state,
                    hyp.updated_at,
                    hyp.revision,
                    hyp.hypothesis_id,
                ),
            )
        return hyp


class SqliteTaskNexoRepository:
    """Repositório de tarefas NEXO."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def criar(self, task: TaskNexo) -> TaskNexo:
        with self._db.transaction() as conn:
            conn.execute(
                """INSERT INTO tasks
                   (id, mission_id, alternative_id, title, description, priority, state,
                    dependencies, completion_criterion, blocked_reason, created_at, updated_at, revision)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    task.id,
                    task.mission_id,
                    task.alternative_id,
                    task.title,
                    task.description,
                    task.priority,
                    task.state,
                    json.dumps(task.dependencies),
                    task.completion_criterion,
                    task.blocked_reason,
                    task.created_at,
                    task.updated_at,
                    task.revision,
                ),
            )
        return task

    def obter(self, task_id: str) -> TaskNexo | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return _task_nexo(row) if row else None

    def listar_por_alternativa(self, alternative_id: str) -> list[TaskNexo]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM tasks WHERE alternative_id = ? ORDER BY created_at",
                (alternative_id,),
            ).fetchall()
        return [_task_nexo(r) for r in rows]

    def atualizar(self, task: TaskNexo) -> TaskNexo:
        with self._db.transaction() as conn:
            conn.execute(
                """UPDATE tasks SET
                   title = ?, description = ?, priority = ?, state = ?,
                   dependencies = ?, completion_criterion = ?, blocked_reason = ?,
                   updated_at = ?, revision = ?
                   WHERE id = ?""",
                (
                    task.title,
                    task.description,
                    task.priority,
                    task.state,
                    json.dumps(task.dependencies),
                    task.completion_criterion,
                    task.blocked_reason,
                    task.updated_at,
                    task.revision,
                    task.id,
                ),
            )
        return task


class SqliteExperimentRepository:
    """Repositório de experimentos NEXO."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def criar(self, exp: Experiment) -> Experiment:
        with self._db.transaction() as conn:
            conn.execute(
                """INSERT INTO experimentos
                   (experimento_id, alternative_id, hypothesis_id, question, procedure,
                    preconditions, approval_criterion, state, result, evidence_ids,
                    result_origin, executed_by, executed_at, created_at, updated_at, revision)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    exp.experimento_id,
                    exp.alternative_id,
                    exp.hypothesis_id,
                    exp.question,
                    exp.procedure,
                    json.dumps(exp.preconditions),
                    exp.approval_criterion,
                    exp.state,
                    exp.result,
                    json.dumps(exp.evidence_ids),
                    exp.result_origin,
                    exp.executed_by,
                    exp.executed_at,
                    exp.created_at,
                    exp.updated_at,
                    exp.revision,
                ),
            )
        return exp

    def obter(self, experimento_id: str) -> Experiment | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM experimentos WHERE experimento_id = ?", (experimento_id,)).fetchone()
        return _experiment(row) if row else None

    def listar_por_hypothesis(self, hypothesis_id: str) -> list[Experiment]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM experimentos WHERE hypothesis_id = ? ORDER BY created_at",
                (hypothesis_id,),
            ).fetchall()
        return [_experiment(r) for r in rows]

    def atualizar(self, exp: Experiment) -> Experiment:
        with self._db.transaction() as conn:
            conn.execute(
                """UPDATE experimentos SET
                   question = ?, procedure = ?, preconditions = ?, approval_criterion = ?,
                   state = ?, result = ?, evidence_ids = ?, result_origin = ?,
                   executed_by = ?, executed_at = ?, updated_at = ?, revision = ?
                   WHERE experimento_id = ?""",
                (
                    exp.question,
                    exp.procedure,
                    json.dumps(exp.preconditions),
                    exp.approval_criterion,
                    exp.state,
                    exp.result,
                    json.dumps(exp.evidence_ids),
                    exp.result_origin,
                    exp.executed_by,
                    exp.executed_at,
                    exp.updated_at,
                    exp.revision,
                    exp.experimento_id,
                ),
            )
        return exp


class SqliteEvidenceRepository:
    """Repositório de evidências NEXO."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def criar(self, ev: Evidence) -> Evidence:
        with self._db.transaction() as conn:
            conn.execute(
                """INSERT INTO evidencias
                   (evidencia_id, type, content, origin, recorded_at, verification_method,
                    experimento_id, checksum)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    ev.evidencia_id,
                    ev.type,
                    ev.content,
                    ev.origin,
                    ev.recorded_at,
                    ev.verification_method,
                    ev.experimento_id,
                    ev.checksum,
                ),
            )
        return ev

    def obter(self, evidencia_id: str) -> Evidence | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM evidencias WHERE evidencia_id = ?", (evidencia_id,)).fetchone()
        return _evidence(row) if row else None

    def listar_por_experimento(self, experimento_id: str) -> list[Evidence]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM evidencias WHERE experimento_id = ? ORDER BY recorded_at",
                (experimento_id,),
            ).fetchall()
        return [_evidence(r) for r in rows]


class SqliteRetrospectRepository:
    """Repositório de pontos de retomada."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def criar(self, rp: RetrospectPoint) -> RetrospectPoint:
        with self._db.transaction() as conn:
            conn.execute(
                """INSERT INTO retrospect_points
                   (mission_id, objective, current_path, last_decision, completed_tasks,
                    pending_items, blocking_items, unverified_hypotheses, next_action, generated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    rp.mission_id,
                    rp.objective,
                    rp.current_path,
                    rp.last_decision,
                    json.dumps(rp.completed_tasks),
                    json.dumps(rp.pending_items),
                    json.dumps(rp.blocking_items),
                    json.dumps(rp.unverified_hypotheses),
                    rp.next_action,
                    rp.generated_at,
                ),
            )
        return rp

    def obter_por_missao(self, mission_id: str) -> RetrospectPoint | None:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM retrospect_points WHERE mission_id = ? ORDER BY generated_at DESC LIMIT 1",
                (mission_id,),
            ).fetchone()
        return _retrospect(row) if row else None


class SqliteCapsuleRepository:
    """Repositório de cápsulas NEXO."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def criar(self, capsula: CapsuleManifest) -> CapsuleManifest:
        with self._db.transaction() as conn:
            conn.execute(
                """INSERT INTO capsulas
                   (capsula_id, format_version, exported_at, counts, entities,
                    retrospect_point, artifact_references, external_references, checksum, criado_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    capsula.capsula_id,
                    capsula.format_version,
                    capsula.exported_at,
                    json.dumps(capsula.counts),
                    json.dumps(capsula.entities),
                    json.dumps(capsula.retrospect_point) if capsula.retrospect_point else None,
                    json.dumps(capsula.artifact_references),
                    json.dumps(capsula.external_references),
                    capsula.checksum,
                    capsula.criado_em,
                ),
            )
        return capsula

    def obter(self, capsula_id: str) -> CapsuleManifest | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM capsulas WHERE capsula_id = ?", (capsula_id,)).fetchone()
        return _capsule(row) if row else None

    def listar(self, limite: int = 50) -> list[CapsuleManifest]:
        with self._db.connect() as conn:
            rows = conn.execute("SELECT * FROM capsulas ORDER BY criado_em DESC LIMIT ?", (limite,)).fetchall()
        return [_capsule(r) for r in rows]


class SqliteDecisionNexoRepository:
    """Repositório de decisões NEXO."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def criar(self, dec: DecisionNexo) -> DecisionNexo:
        with self._db.transaction() as conn:
            conn.execute(
                """INSERT INTO decisoes_nexo
                   (decisao_id, mission_id, context, alternatives_considered, chosen_alternative_id,
                    justification, evidence_ids, revisit_conditions, decided_at, revision)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    dec.decisao_id,
                    dec.mission_id,
                    dec.context,
                    json.dumps(dec.alternatives_considered),
                    dec.chosen_alternative_id,
                    dec.justification,
                    json.dumps(dec.evidence_ids),
                    json.dumps(dec.revisit_conditions),
                    dec.decided_at,
                    dec.revision,
                ),
            )
        return dec

    def listar_por_missao(self, mission_id: str) -> list[DecisionNexo]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM decisoes_nexo WHERE mission_id = ? ORDER BY decided_at DESC",
                (mission_id,),
            ).fetchall()
        return [_decision_nexo(r) for r in rows]


# Helper para now_iso
def now_iso() -> str:
    return datetime.now().isoformat()
