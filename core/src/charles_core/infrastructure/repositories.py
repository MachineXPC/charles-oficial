"""Repositórios SQLite. Todo SQL é parametrizado (nunca concatenado) — sem SQL injection."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import date, datetime

from ..application.ports import AuditEntry, OutboxItem, TotpAttempt, TotpOutcome
from ..domain.auditoria import FiltroAuditoria
from ..domain.auth import ApiToken, Scope, Session, SessionKind, User
from ..domain.errors import NotFoundError, ValidationFailedError
from ..domain.monitoring import AlertSeverity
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
from .db import Database, from_db, from_db_required, to_db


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
            args.append(_like(filtro.evento) + "%")
        if filtro.texto:
            onde.append("(detail LIKE ? ESCAPE '\\' OR COALESCE(ip, '') LIKE ? ESCAPE '\\')")
            padrao = "%" + _like(filtro.texto) + "%"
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


def _like(texto: str) -> str:
    """Escapa os curingas do LIKE: o texto do Daniel é procurado literalmente."""
    return texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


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
