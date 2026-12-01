"""Kanban: projetos, prazos, fuso horário da casa e migração de bancos antigos."""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from core_helpers import ORIGIN, FakeClock, login

from charles_core.application.tasks import TaskService
from charles_core.domain.errors import ValidationFailedError
from charles_core.domain.tasks import (
    UNSET,
    Column,
    DueState,
    Priority,
    Task,
    TaskDraft,
    TaskPatch,
    clean_project,
    due_state,
)
from charles_core.infrastructure.db import Database
from charles_core.infrastructure.repositories import SqliteTaskRepository

H = {"Origin": ORIGIN}
SP = ZoneInfo("America/Sao_Paulo")


def _task(due: date | None, column: Column = Column.NEXT) -> Task:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    return Task(1, "x", "", column, Priority.NORMAL, 1, now, now, None, None, due)


class TestRules:
    def test_clean_project(self) -> None:
        assert clean_project("  Home   lab ") == "Home lab"
        assert clean_project("") is None and clean_project(None) is None
        for bad in ["x" * 31, "proj<script>", "a;b"]:
            with pytest.raises(ValidationFailedError):
                clean_project(bad)

    @pytest.mark.parametrize(
        ("delta", "state"),
        [(-1, DueState.OVERDUE), (0, DueState.TODAY), (2, DueState.SOON), (3, DueState.LATER)],
    )
    def test_due_state(self, delta: int, state: DueState) -> None:
        today = date(2026, 3, 10)
        assert due_state(_task(today + timedelta(days=delta)), today) is state

    def test_done_or_undated_tasks_have_no_due_state(self) -> None:
        today = date(2026, 3, 10)
        assert due_state(_task(None), today) is None
        assert due_state(_task(today - timedelta(days=5), Column.DONE), today) is None


class TestService:
    def _service(self, db: Database, clock: FakeClock) -> TaskService:
        return TaskService(SqliteTaskRepository(db), clock, 3, SP)

    def test_today_uses_home_timezone(self, db: Database) -> None:
        # 01:30 UTC de 11/03 ainda é 22:30 de 10/03 em São Paulo.
        clock = FakeClock(datetime(2026, 3, 11, 1, 30, tzinfo=UTC))
        assert self._service(db, clock).today() == date(2026, 3, 10)

    def test_board_counts_projects_and_overdue(self, db: Database, clock: FakeClock) -> None:
        svc = self._service(db, clock)
        today = svc.today()
        svc.create(TaskDraft("a", project="ADS", due_date=today - timedelta(days=1)))
        svc.create(TaskDraft("b", project="ADS"))
        svc.create(TaskDraft("c", project="Homelab", column=Column.DONE, due_date=today - timedelta(days=9)))
        board = svc.board()
        assert board.overdue == 1  # a concluída não conta
        assert [(p.name, p.open_tasks, p.overdue) for p in board.projects] == [("ADS", 2, 1), ("Homelab", 0, 0)]
        assert [t.title for t in svc.board(project="ADS").tasks] == ["a", "b"]  # prazo mais próximo primeiro

    def test_patch_distinguishes_unset_from_clear(self, db: Database, clock: FakeClock) -> None:
        svc = self._service(db, clock)
        task = svc.create(TaskDraft("a", project="ADS", due_date=svc.today()))
        same = svc.update(task.id, TaskPatch(title="b"))
        assert same.project == "ADS" and same.due_date == svc.today()
        cleared = svc.update(task.id, TaskPatch(project=None, due_date=None))
        assert cleared.project is None and cleared.due_date is None
        assert TaskPatch().project is UNSET


def test_migration_keeps_existing_tasks(tmp_path: Path) -> None:
    path = tmp_path / "antigo.db"
    sql = (
        Path(__file__).resolve().parents[1] / "src/charles_core/infrastructure/migrations/001_initial.sql"
    ).read_text()
    conn = sqlite3.connect(path)
    conn.executescript(sql)
    conn.execute("CREATE TABLE schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
    conn.execute("INSERT INTO schema_migrations VALUES ('001_initial.sql', '2026-01-01T00:00:00+00:00')")
    conn.execute(
        "INSERT INTO tasks (title, notes, column_name, priority, position, created_at, updated_at)"
        " VALUES ('antiga', '', 'next', 'normal', 1, '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
    )
    conn.commit()
    conn.close()

    db = Database(path)
    db.initialize()  # aplica só a 002
    tasks = SqliteTaskRepository(db).list()
    assert [(t.title, t.project, t.due_date) for t in tasks] == [("antiga", None, None)]
    db.initialize()  # rodar de novo não quebra


def test_api_projects_and_due_dates(client: Any) -> None:
    login(client)
    today = date.fromisoformat(client.get("/api/v1/tasks").json()["today"])
    due = (today - timedelta(days=1)).isoformat()
    created = client.post("/api/v1/tasks", json={"title": "Relatório", "project": " TCC ", "due_date": due}, headers=H)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["project"] == "TCC" and body["due_state"] == "overdue"

    board = client.get("/api/v1/tasks", params={"project": "TCC"}).json()
    assert {t["title"] for t in board["tasks"]} == {"Relatório"}
    assert board["overdue"] >= 1 and any(p["name"] == "TCC" for p in board["projects"])

    tid = body["id"]
    kept = client.patch(f"/api/v1/tasks/{tid}", json={"notes": "só nota"}, headers=H).json()
    assert kept["project"] == "TCC" and kept["due_date"] == due
    cleared = client.patch(f"/api/v1/tasks/{tid}", json={"project": None, "due_date": None}, headers=H).json()
    assert cleared["project"] is None and cleared["due_state"] is None
    bad = client.post("/api/v1/tasks", json={"title": "x", "due_date": "31/12/2026"}, headers=H)
    assert bad.status_code == 422
