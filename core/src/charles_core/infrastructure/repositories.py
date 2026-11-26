"""Repositórios SQLite. Todo SQL é parametrizado (nunca concatenado) — sem SQL injection."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import date, datetime

from ..application.ports import AuditEntry, OutboxItem, TotpAttempt, TotpOutcome
from ..domain.auth import ApiToken, Scope, Session, SessionKind, User
from ..domain.errors import NotFoundError
from ..domain.monitoring import AlertSeverity
from ..domain.notify import TrackedAlert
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
    )


class SqliteTaskRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def list(self, column: Column | None = None, project: str | None = None) -> list[Task]:
        clauses: list[str] = []
        params: list[str] = []
        if column is not None:
            clauses.append("column_name = ?")
            params.append(column.value)
        if project is not None:
            clauses.append("project = ?")
            params.append(project)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._db.connect() as conn:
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
    @staticmethod
    def _check_wip(conn: sqlite3.Connection, target: Column, wip_limit: int) -> None:
        if target is Column.DOING and wip_limit > 0:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM tasks WHERE column_name = ?", (Column.DOING.value,)
            ).fetchone()
            ensure_wip_capacity(target, int(row["n"]), wip_limit)

    @staticmethod
    def _next_position(conn: sqlite3.Connection, column: Column) -> int:
        row = conn.execute(
            "SELECT COALESCE(MAX(position), 0) AS p FROM tasks WHERE column_name = ?", (column.value,)
        ).fetchone()
        return int(row["p"]) + 1

    def add(self, draft: TaskDraft, now: datetime, wip_limit: int) -> Task:
        with self._db.transaction() as conn:
            self._check_wip(conn, draft.column, wip_limit)
            cur = conn.execute(
                "INSERT INTO tasks (title, notes, column_name, priority, position, created_at, updated_at,"
                " completed_at, project, due_date) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    draft.title,
                    draft.notes,
                    draft.column.value,
                    draft.priority.value,
                    self._next_position(conn, draft.column),
                    to_db(now),
                    to_db(now),
                    to_db(now) if draft.column is Column.DONE else None,
                    draft.project,
                    draft.due_date.isoformat() if draft.due_date else None,
                ),
            )
            task_id = int(cur.lastrowid or 0)
        return self.get(task_id)

    def move(self, task_id: int, column: Column, now: datetime, wip_limit: int) -> Task:
        with self._db.transaction() as conn:
            row = conn.execute("SELECT column_name FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if row is None:
                raise NotFoundError(f"Tarefa {task_id} não encontrada.")
            if row["column_name"] != column.value:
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
        o limite WIP (senão uma edição lida antes de um "mover" poderia devolver a tarefa à coluna antiga)."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                "UPDATE tasks SET title = ?, notes = ?, priority = ?, updated_at = ?, project = ?, due_date = ?"
                " WHERE id = ?",
                (
                    task.title,
                    task.notes,
                    task.priority.value,
                    to_db(task.updated_at),
                    task.project,
                    task.due_date.isoformat() if task.due_date else None,
                    task.id,
                ),
            )
            if cur.rowcount == 0:
                raise NotFoundError(f"Tarefa {task.id} não encontrada.")
        return self.get(task.id)

    def delete(self, task_id: int) -> None:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))

    def count(self, column: Column) -> int:
        with self._db.connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM tasks WHERE column_name = ?", (column.value,)).fetchone()
        return int(row["n"])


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
