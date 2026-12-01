"""Limite de "Fazendo" (WIP) sob concorrência: nunca passa do limite, nem com pedidos simultâneos."""

from __future__ import annotations

import threading
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from core_helpers import FakeClock

from charles_core.application.tasks import TaskService
from charles_core.domain.errors import WipLimitExceededError
from charles_core.domain.tasks import Column, TaskDraft, TaskPatch
from charles_core.infrastructure.db import Database
from charles_core.infrastructure.repositories import SqliteTaskRepository


def service(db: Database, clock: FakeClock, wip: int = 3) -> TaskService:
    return TaskService(SqliteTaskRepository(db), clock, wip, ZoneInfo("America/Sao_Paulo"))


def race(n: int, fn: Any) -> list[object]:
    barrier = threading.Barrier(n)
    results: list[object] = [None] * n

    def worker(i: int) -> None:
        barrier.wait()
        try:
            results[i] = fn(i)
        except Exception as exc:
            results[i] = exc

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    return results


def doing(db: Database, clock: FakeClock) -> int:
    return len(service(db, clock).list(Column.DOING))


def test_normal_create_move_and_other_columns(db: Database, clock: FakeClock) -> None:
    tasks = service(db, clock, wip=1)
    a = tasks.create(TaskDraft("A", column=Column.NEXT))
    assert tasks.move(a.id, Column.DOING).column is Column.DOING
    b = tasks.create(TaskDraft("B", column=Column.NEXT))
    with pytest.raises(WipLimitExceededError):
        tasks.move(b.id, Column.DOING)
    with pytest.raises(WipLimitExceededError):
        tasks.create(TaskDraft("C", column=Column.DOING))
    # Com "Fazendo" cheio, as outras colunas continuam livres.
    assert tasks.move(b.id, Column.SOMEDAY).column is Column.SOMEDAY
    assert tasks.create(TaskDraft("D", column=Column.DONE)).column is Column.DONE
    assert tasks.move(a.id, Column.DONE).completed_at is not None
    assert tasks.move(b.id, Column.DOING).column is Column.DOING  # liberou a vaga


def test_limit_zero_means_no_limit(db: Database, clock: FakeClock) -> None:
    tasks = service(db, clock, wip=0)
    for i in range(6):
        tasks.create(TaskDraft(f"T{i}", column=Column.DOING))
    assert doing(db, clock) == 6


def test_concurrent_creates_never_exceed_limit(db: Database, clock: FakeClock) -> None:
    results = race(10, lambda i: service(db, clock, wip=3).create(TaskDraft(f"T{i}", column=Column.DOING)))
    assert sum(not isinstance(r, Exception) for r in results) == 3
    assert all(isinstance(r, WipLimitExceededError) for r in results if isinstance(r, Exception))
    assert doing(db, clock) == 3


def test_concurrent_moves_never_exceed_limit(db: Database, clock: FakeClock) -> None:
    ids = [service(db, clock).create(TaskDraft(f"T{i}", column=Column.NEXT)).id for i in range(8)]
    results = race(8, lambda i: service(db, clock, wip=2).move(ids[i], Column.DOING))
    assert sum(not isinstance(r, Exception) for r in results) == 2
    assert doing(db, clock) == 2


def test_mixed_concurrent_creates_and_moves(db: Database, clock: FakeClock) -> None:
    ids = [service(db, clock).create(TaskDraft(f"N{i}", column=Column.NEXT)).id for i in range(5)]

    def op(i: int) -> object:
        tasks = service(db, clock, wip=3)
        if i % 2:
            return tasks.move(ids[i // 2], Column.DOING)
        return tasks.create(TaskDraft(f"C{i}", column=Column.DOING))

    race(10, op)
    assert doing(db, clock) == 3


def test_edit_cannot_resurrect_a_task_into_doing(db: Database, clock: FakeClock) -> None:
    """Uma edição lida ANTES de um "mover" não pode devolver a tarefa à coluna antiga."""
    tasks = service(db, clock, wip=1)
    task = tasks.create(TaskDraft("A", column=Column.DOING))
    stale = tasks.get(task.id)  # alguém abriu a edição com a tarefa em "Fazendo"
    tasks.move(task.id, Column.DONE)
    tasks.create(TaskDraft("B", column=Column.DOING))  # a vaga foi usada
    repo = SqliteTaskRepository(db)
    repo.save_details(stale)  # a edição antiga é gravada
    assert repo.get(task.id).column is Column.DONE
    assert doing(db, clock) == 1
    edited = tasks.update(task.id, TaskPatch(title="A editada"))
    assert edited.column is Column.DONE and edited.title == "A editada"


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(datetime(2026, 11, 26, 12, 0, tzinfo=UTC))
