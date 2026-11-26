"""Workspace (Etapa 2): projetos genéricos, registros, subtarefas, atividade, resumo, permissões,
migração de bancos antigos e concorrência."""

from __future__ import annotations

import sqlite3
import threading
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from core_helpers import ORIGIN, FakeClock, login

from charles_core.application.tasks import TaskService
from charles_core.application.workspace import WorkspaceService
from charles_core.cli import main as admin
from charles_core.domain.errors import NotFoundError, ValidationFailedError, WipLimitExceededError
from charles_core.domain.projects import (
    EntryDraft,
    EntryKind,
    EntryPatch,
    EntryStatus,
    Progress,
    ProjectDraft,
    ProjectPatch,
    ProjectStatus,
    activity_label,
    clean_url,
    entry_status_label,
)
from charles_core.domain.tasks import Column, TaskDraft, TaskPatch
from charles_core.infrastructure.db import Database
from charles_core.infrastructure.repositories import (
    SqliteActivityLog,
    SqliteEntryRepository,
    SqliteProjectRepository,
    SqliteTaskRepository,
)

H = {"Origin": ORIGIN}
SP = ZoneInfo("America/Sao_Paulo")
MIGRATIONS = Path(__file__).resolve().parents[1] / "src/charles_core/infrastructure/migrations"


def _services(db: Database, clock: FakeClock, wip: int = 3) -> tuple[TaskService, WorkspaceService]:
    projects, activity = SqliteProjectRepository(db), SqliteActivityLog(db)
    tasks = TaskService(SqliteTaskRepository(db), clock, wip, SP, activity=activity, projects=projects)
    return tasks, WorkspaceService(projects, SqliteEntryRepository(db), activity, tasks, clock)


# ------------------------------------------------------------------ domínio
class TestDomain:
    @pytest.mark.parametrize(
        "value", ["https://arxiv.org/abs/1234", "http://192.168.1.10/x", "/srv/projetos/cpu", "~/notas.md", "./a.v"]
    )
    def test_clean_url_accepts_links_and_paths(self, value: str) -> None:
        assert clean_url(value) == value

    @pytest.mark.parametrize(
        "value", ["javascript:alert(1)", "data:text/html,x", "JAVASCRIPT:x", "ftp://x", "nome solto", "https://"]
    )
    def test_clean_url_rejects_dangerous_or_vague(self, value: str) -> None:
        with pytest.raises(ValidationFailedError):
            clean_url(value)

    def test_empty_url_is_none(self) -> None:
        assert clean_url("  ") is None and clean_url(None) is None

    def test_status_labels_depend_on_kind(self) -> None:
        assert entry_status_label(EntryKind.HYPOTHESIS, EntryStatus.DROPPED) == "refutada"
        assert entry_status_label(EntryKind.ISSUE, EntryStatus.DONE) == "resolvido"
        assert entry_status_label(EntryKind.NOTE, EntryStatus.DONE) == "concluído"

    def test_activity_labels(self) -> None:
        assert activity_label("task_done") == "concluiu a tarefa"
        assert activity_label("decision_added") == "registrou decisão"
        assert activity_label("hypothesis_updated") == "atualizou hipótese"
        assert activity_label("algo_novo") == "algo_novo"

    def test_percent(self) -> None:
        assert Progress(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, None).percent is None
        assert Progress(3, 1, 0, 0, 0, 0, 0, 0, 0, 0, None).percent == 33


# ------------------------------------------------------------------ projetos
class TestProjects:
    def test_create_and_unique_name_ignoring_case_and_accents(self, db: Database, clock: FakeClock) -> None:
        _, ws = _services(db, clock)
        p = ws.create(ProjectDraft("Computador Ternário", objectives="Somador ternário"), "daniel")
        assert p.status is ProjectStatus.ACTIVE and p.objectives == "Somador ternário"
        for clash in ["computador ternário", "COMPUTADOR TERNÁRIO", "  Computador   Ternário "]:
            with pytest.raises(ValidationFailedError, match="Já existe"):
                ws.create(ProjectDraft(clash), "daniel")
        assert [a.action for a in ws.activity(p.id)] == ["project_created"]

    def test_rename_keeps_tasks_and_updates_their_label(self, db: Database, clock: FakeClock) -> None:
        tasks, ws = _services(db, clock)
        task = tasks.create(TaskDraft("Estudar lógica ternária", project="CPU3"), "daniel")
        project = ws.find("cpu3")
        assert project is not None and task.project_id == project.id
        ws.update(project.id, ProjectPatch(name="Computador Ternário"), "daniel")
        assert tasks.get(task.id).project == "Computador Ternário"
        assert [t.id for t in tasks.list(project="computador ternário")] == [task.id]
        assert tasks.list(project="CPU3") == []
        actions = [a.action for a in ws.activity(project.id)]
        assert "project_renamed" in actions

    def test_rename_to_existing_name_is_refused(self, db: Database, clock: FakeClock) -> None:
        _, ws = _services(db, clock)
        a = ws.create(ProjectDraft("A"), "daniel")
        ws.create(ProjectDraft("B"), "daniel")
        with pytest.raises(ValidationFailedError):
            ws.update(a.id, ProjectPatch(name="b"), "daniel")

    def test_noop_update_does_not_pollute_history(self, db: Database, clock: FakeClock) -> None:
        _, ws = _services(db, clock)
        p = ws.create(ProjectDraft("A", description="x"), "daniel")
        ws.update(p.id, ProjectPatch(description="x"), "daniel")
        assert len(ws.activity(p.id)) == 1

    def test_task_label_reuses_existing_project_in_other_case(self, db: Database, clock: FakeClock) -> None:
        tasks, ws = _services(db, clock)
        ws.create(ProjectDraft("Árvore"), "daniel")
        t = tasks.create(TaskDraft("x", project="árvore"), "daniel")
        assert t.project == "Árvore"  # nome canônico, sem criar outro projeto
        assert [v.project.name for v in ws.projects()] == ["Árvore"]

    def test_archived_project_is_frozen_until_reactivated(self, db: Database, clock: FakeClock) -> None:
        tasks, ws = _services(db, clock)
        old = tasks.create(TaskDraft("antiga", project="Velho"), "daniel")
        p = ws.find("Velho")
        assert p is not None
        ws.update(p.id, ProjectPatch(status=ProjectStatus.ARCHIVED), "daniel")
        assert ws.projects() == [] and len(ws.projects(include_archived=True)) == 1
        with pytest.raises(ValidationFailedError, match="arquivado"):
            tasks.create(TaskDraft("nova", project="Velho"), "daniel")
        with pytest.raises(ValidationFailedError, match="arquivado"):
            ws.add_entry(p.id, EntryDraft(EntryKind.NOTE, "nota"), "daniel")
        with pytest.raises(ValidationFailedError, match="arquivado"):
            tasks.create(TaskDraft("sub", parent_id=old.id), "daniel")
        # Editar o que já existe continua possível (o projeto é o mesmo).
        assert tasks.update(old.id, TaskPatch(notes="ok")).notes == "ok"
        ws.update(p.id, ProjectPatch(status=ProjectStatus.ACTIVE), "daniel")
        assert tasks.create(TaskDraft("nova", project="Velho"), "daniel").project == "Velho"

    def test_concurrent_tasks_with_new_label_create_one_project(self, db: Database, clock: FakeClock) -> None:
        tasks, ws = _services(db, clock, wip=0)
        errors: list[BaseException] = []
        barrier = threading.Barrier(8)

        def worker(i: int) -> None:
            try:
                barrier.wait()
                tasks.create(TaskDraft(f"t{i}", project="Rede" if i % 2 else "rede"), "daniel")
            except BaseException as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert errors == []
        views = ws.projects()
        assert len(views) == 1 and views[0].progress.tasks_total == 8


# ------------------------------------------------------------------ subtarefas
class TestSubtasks:
    def test_subtask_inherits_project_and_counts_on_board(self, db: Database, clock: FakeClock) -> None:
        tasks, _ = _services(db, clock)
        parent = tasks.create(TaskDraft("Projetar ULA", project="CPU"), "daniel")
        a = tasks.create(TaskDraft("Somador", parent_id=parent.id), "daniel")
        tasks.create(TaskDraft("Comparador", parent_id=parent.id), "daniel")
        assert a.project == "CPU" and a.parent_id == parent.id and a.project_id == parent.project_id
        tasks.move(a.id, Column.DONE)
        board = tasks.board()
        assert [t.id for t in board.tasks] == [parent.id]  # subtarefas não viram cartões
        assert board.subtasks[parent.id] == (1, 2)
        assert [t.title for t in tasks.subtasks(parent.id)] == ["Somador", "Comparador"]

    def test_only_one_level_and_same_project(self, db: Database, clock: FakeClock) -> None:
        tasks, _ = _services(db, clock)
        parent = tasks.create(TaskDraft("p", project="A"), "daniel")
        child = tasks.create(TaskDraft("c", parent_id=parent.id), "daniel")
        with pytest.raises(ValidationFailedError, match="um nível"):
            tasks.create(TaskDraft("neto", parent_id=child.id), "daniel")
        with pytest.raises(ValidationFailedError, match="mesmo projeto"):
            tasks.create(TaskDraft("x", parent_id=parent.id, project="B"), "daniel")
        with pytest.raises(ValidationFailedError, match="mesmo projeto"):
            tasks.update(child.id, TaskPatch(project="B"))
        with pytest.raises(NotFoundError):
            tasks.create(TaskDraft("órfã", parent_id=9999), "daniel")

    def test_parent_project_change_moves_subtasks(self, db: Database, clock: FakeClock) -> None:
        tasks, _ = _services(db, clock)
        parent = tasks.create(TaskDraft("p", project="A"), "daniel")
        child = tasks.create(TaskDraft("c", parent_id=parent.id), "daniel")
        moved = tasks.update(parent.id, TaskPatch(project="B"))
        assert tasks.get(child.id).project == "B" and tasks.get(child.id).project_id == moved.project_id
        tasks.update(parent.id, TaskPatch(project=None))
        assert tasks.get(child.id).project is None

    def test_subtasks_do_not_count_for_wip(self, db: Database, clock: FakeClock) -> None:
        tasks, _ = _services(db, clock, wip=2)
        a = tasks.create(TaskDraft("a", column=Column.DOING), "daniel")
        for i in range(3):  # 3 subtarefas em "Fazendo" não ocupam as vagas do limite
            sub = tasks.create(TaskDraft(f"a.{i}", parent_id=a.id), "daniel")
            assert tasks.move(sub.id, Column.DOING).column is Column.DOING
        b = tasks.create(TaskDraft("b", column=Column.NEXT), "daniel")
        assert tasks.move(b.id, Column.DOING).column is Column.DOING  # 2ª tarefa principal: cabe
        with pytest.raises(WipLimitExceededError):
            tasks.create(TaskDraft("c", column=Column.DOING), "daniel")  # 3ª principal: não cabe

    def test_deleting_parent_deletes_subtasks(self, db: Database, clock: FakeClock) -> None:
        tasks, _ = _services(db, clock)
        parent = tasks.create(TaskDraft("p"), "daniel")
        child = tasks.create(TaskDraft("c", parent_id=parent.id), "daniel")
        tasks.delete(parent.id)
        with pytest.raises(NotFoundError):
            tasks.get(child.id)


# ------------------------------------------------------------------ registros e resumo
class TestEntriesAndBriefing:
    def test_entries_lifecycle_progress_and_history(self, db: Database, clock: FakeClock) -> None:
        tasks, ws = _services(db, clock)
        p = ws.create(ProjectDraft("MicroAI"), "daniel")
        h = ws.add_entry(p.id, EntryDraft(EntryKind.HYPOTHESIS, "Rede de 2 bits cabe no ESP32"), "token:claude-mcp")
        e = ws.add_entry(p.id, EntryDraft(EntryKind.EXPERIMENT, "Medir RAM", parent_id=h.id), "token:claude-mcp")
        ws.add_entry(p.id, EntryDraft(EntryKind.RESULT, "Usou 180 KB", parent_id=e.id), "daniel")
        bug = ws.add_entry(p.id, EntryDraft(EntryKind.ISSUE, "Estouro de pilha"), "daniel")
        ws.add_entry(p.id, EntryDraft(EntryKind.MILESTONE, "Protótipo", status=EntryStatus.DONE), "daniel")
        ws.add_entry(p.id, EntryDraft(EntryKind.MILESTONE, "Cancelada", status=EntryStatus.DROPPED), "daniel")
        tasks.create(TaskDraft("Treinar", project="MicroAI", column=Column.DONE), "daniel")
        tasks.create(TaskDraft("Portar", project="MicroAI"), "daniel")
        pr = ws.progress(p.id)
        assert (pr.tasks_total, pr.tasks_done, pr.percent) == (2, 1, 50)
        assert (pr.milestones_total, pr.milestones_done, pr.open_issues, pr.entries_total) == (1, 1, 1, 6)
        assert e.author == "token:claude-mcp"
        fixed = ws.update_entry(bug.id, EntryPatch(status=EntryStatus.DONE), "daniel")
        assert fixed.status is EntryStatus.DONE and ws.progress(p.id).open_issues == 0
        assert ws.activity(p.id)[0].detail == "Estouro de pilha → done"
        ws.delete_entry(bug.id, "daniel")
        with pytest.raises(NotFoundError):
            ws.entry(bug.id)

    def test_parent_entry_must_belong_to_same_project(self, db: Database, clock: FakeClock) -> None:
        _, ws = _services(db, clock)
        a = ws.create(ProjectDraft("A"), "daniel")
        b = ws.create(ProjectDraft("B"), "daniel")
        foreign = ws.add_entry(b.id, EntryDraft(EntryKind.NOTE, "segredo de B"), "daniel")
        msgs = []
        for parent in (foreign.id, 99999):
            with pytest.raises(ValidationFailedError) as exc:
                ws.add_entry(a.id, EntryDraft(EntryKind.NOTE, "x", parent_id=parent), "daniel")
            msgs.append(str(exc.value).replace(str(parent), "N"))
        assert msgs[0] == msgs[1]  # não revela se o registro existe em outro projeto

    def test_briefing_is_isolated_and_ordered(self, db: Database, clock: FakeClock) -> None:
        tasks, ws = _services(db, clock)
        a = ws.create(ProjectDraft("A", context="Só sobre A"), "daniel")
        b = ws.create(ProjectDraft("B"), "daniel")
        today = ws.today()
        ws.add_entry(b.id, EntryDraft(EntryKind.ISSUE, "problema de B"), "daniel")
        tasks.create(TaskDraft("tarefa de B", project="B", column=Column.DOING), "daniel")
        ws.add_entry(a.id, EntryDraft(EntryKind.ISSUE, "problema de A"), "daniel")
        ws.add_entry(a.id, EntryDraft(EntryKind.MILESTONE, "depois", happens_on=today + timedelta(days=30)), "daniel")
        ws.add_entry(a.id, EntryDraft(EntryKind.MILESTONE, "antes", happens_on=today + timedelta(days=3)), "daniel")
        ws.add_entry(a.id, EntryDraft(EntryKind.MILESTONE, "feita", status=EntryStatus.DONE), "daniel")
        late = tasks.create(TaskDraft("atrasada", project="A", due_date=today - timedelta(days=1)), "daniel")
        tasks.create(TaskDraft("agora", project="A", column=Column.DOING), "daniel")
        brief = ws.briefing(a.id)
        assert brief.project.context == "Só sobre A"
        assert [e.title for e in brief.open_issues] == ["problema de A"]
        assert [m.title for m in brief.milestones] == ["antes", "depois"]
        assert [t.title for t in brief.doing] == ["agora"] and [t.id for t in brief.overdue] == [late.id]
        everything = repr(brief)
        assert "de B" not in everything

    def test_activity_keeps_only_recent(self, db: Database, clock: FakeClock, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(SqliteActivityLog, "KEEP_PER_PROJECT", 5)
        _, ws = _services(db, clock)
        p = ws.create(ProjectDraft("A"), "daniel")
        for i in range(12):
            ws.add_entry(p.id, EntryDraft(EntryKind.NOTE, f"n{i}"), "daniel")
        history = ws.activity(p.id, 50)
        assert len(history) == 5 and history[0].detail == "n11"


# ------------------------------------------------------------------ migração
def test_migration_005_turns_labels_into_projects(tmp_path: Path) -> None:
    path = tmp_path / "antigo.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
    for script in sorted(MIGRATIONS.glob("00[1-4]_*.sql")):
        for statement in (s.strip() for s in script.read_text().split(";")):
            if statement:
                conn.execute(statement)
        conn.execute("INSERT INTO schema_migrations VALUES (?, '2026-01-01T00:00:00+00:00')", (script.name,))
    rows = [("a", "ADS", "2026-01-01"), ("b", "ads", "2026-01-02"), ("c", "Homelab", "2026-01-03"), ("d", None, "x")]
    for title, project, day in rows:
        conn.execute(
            "INSERT INTO tasks (title, notes, column_name, priority, position, created_at, updated_at, project)"
            " VALUES (?, '', 'next', 'normal', 1, ?, ?, ?)",
            (title, f"{day}T00:00:00+00:00" if day != "x" else "2026-01-04T00:00:00+00:00", "2026-01-05", project),
        )
    conn.commit()
    conn.close()

    db = Database(path)
    db.initialize()
    projects = SqliteProjectRepository(db).list()
    assert sorted(p.name for p in projects) == ["ADS", "Homelab"]
    by_title = {t.title: t for t in SqliteTaskRepository(db).list()}
    assert by_title["a"].project == by_title["b"].project == "ADS"
    assert by_title["a"].project_id == by_title["b"].project_id is not None
    assert by_title["d"].project is None and by_title["d"].project_id is None
    assert len(by_title) == 4  # nada se perdeu
    db.initialize()  # rodar de novo não muda nada
    assert len(SqliteProjectRepository(db).list()) == 2
    with sqlite3.connect(path) as raw:
        assert raw.execute("PRAGMA foreign_key_check").fetchall() == []
        assert raw.execute("PRAGMA integrity_check").fetchone() == ("ok",)


# ------------------------------------------------------------------ API
def test_api_full_flow(client: Any) -> None:
    login(client)
    created = client.post(
        "/api/v1/projects",
        json={"name": "Ferramenta de rede", "objectives": "Mapear a LAN", "context": "Rodar no PC, não nos Pis"},
        headers=H,
    )
    assert created.status_code == 201, created.text
    pid = created.json()["id"]
    assert client.post("/api/v1/projects", json={"name": "ferramenta de rede"}, headers=H).status_code == 422

    entry = client.post(
        f"/api/v1/projects/{pid}/entries",
        json={"kind": "reference", "title": "RFC 8375", "url": "https://www.rfc-editor.org/rfc/rfc8375"},
        headers=H,
    )
    assert entry.status_code == 201, entry.text
    assert entry.json()["author"] == "daniel" and entry.json()["kind_label"] == "Referência"
    bad = client.post(
        f"/api/v1/projects/{pid}/entries",
        json={"kind": "reference", "title": "x", "url": "javascript:alert(1)"},
        headers=H,
    )
    assert bad.status_code == 422
    assert (
        client.post(f"/api/v1/projects/{pid}/entries", json={"kind": "spell", "title": "x"}, headers=H).status_code
        == 422
    )

    task = client.post(
        "/api/v1/tasks", json={"title": "Scanner ARP", "project": "Ferramenta de rede"}, headers=H
    ).json()
    sub = client.post("/api/v1/tasks", json={"title": "Ler tabela ARP", "parent_id": task["id"]}, headers=H)
    assert sub.status_code == 201 and sub.json()["project"] == "Ferramenta de rede"
    full = client.get(f"/api/v1/tasks/{task['id']}").json()
    assert full["subtasks"] == {"done": 0, "total": 1} and full["items"][0]["title"] == "Ler tabela ARP"
    board = client.get("/api/v1/tasks").json()
    assert all(t["parent_id"] is None for t in board["tasks"])

    detail = client.get(f"/api/v1/projects/{pid}").json()
    assert detail["progress"]["tasks_total"] == 1 and detail["progress"]["subtasks_total"] == 1
    assert detail["entry_counts"] == {"reference": 1}
    assert detail["tasks"][0]["items"][0]["title"] == "Ler tabela ARP"

    resume = client.get(f"/api/v1/projects/{pid}/resume").json()
    assert resume["project"]["context"] == "Rodar no PC, não nos Pis" and resume["next"][0]["title"] == "Scanner ARP"

    patched = client.patch(f"/api/v1/projects/{pid}", json={"status": "paused", "repo_url": None}, headers=H).json()
    assert patched["status"] == "paused" and patched["status_label"] == "pausado"
    listed = client.get("/api/v1/projects").json()
    assert any(p["name"] == "Ferramenta de rede" for p in listed["projects"])
    assert {k["kind"] for k in listed["entry_kinds"]} >= {"hypothesis", "experiment", "result", "decision"}

    eid = entry.json()["id"]
    assert (
        client.patch(f"/api/v1/entries/{eid}", json={"status": "done"}, headers=H).json()["status_label"] == "concluído"
    )
    assert client.delete(f"/api/v1/entries/{eid}", headers=H).status_code == 204
    actions = [a["action"] for a in client.get(f"/api/v1/projects/{pid}/activity").json()["activity"]]
    assert {"project_created", "reference_added", "task_created", "subtask_created", "project_paused"} <= set(actions)
    assert client.get("/api/v1/projects/999999").status_code == 404


def test_api_scopes_and_human_only_delete(client: Any) -> None:
    auth = client.container.auth
    only_tasks, _ = auth.create_token("tarefas", ["tasks:read", "tasks:write"], None)
    reader, _ = auth.create_token("leitor", ["projects:read"], None)
    writer, _ = auth.create_token("escritor", ["projects:read", "projects:write"], None)

    def bearer(token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    assert client.get("/api/v1/projects", headers=bearer(only_tasks)).status_code == 403
    assert client.get("/api/v1/projects", headers=bearer(reader)).status_code == 200
    assert client.post("/api/v1/projects", json={"name": "X"}, headers=bearer(reader)).status_code == 403
    made = client.post("/api/v1/projects", json={"name": "X"}, headers=bearer(writer))
    assert made.status_code == 201
    entry = client.post(
        f"/api/v1/projects/{made.json()['id']}/entries", json={"kind": "note", "title": "n"}, headers=bearer(writer)
    )
    assert entry.json()["author"] == "token:escritor"
    assert client.delete(f"/api/v1/entries/{entry.json()['id']}", headers=bearer(writer)).status_code == 403


def test_api_locked_screen_hides_projects(client: Any) -> None:
    login(client)
    assert client.get("/api/v1/projects").status_code == 200
    assert client.post("/api/v1/auth/lock", headers=H).status_code == 200
    assert client.get("/api/v1/projects").status_code == 423


def test_api_requires_login_and_origin(client: Any) -> None:
    assert client.get("/api/v1/projects").status_code == 401
    login(client)
    assert (
        client.post("/api/v1/projects", json={"name": "Y"}, headers={"Origin": "https://mal.example"}).status_code
        == 403
    )


def test_demo_seeds_an_example_project(client: Any) -> None:
    login(client)
    projects = {p["name"]: p for p in client.get("/api/v1/projects").json()["projects"]}
    homelab = projects["Homelab"]
    assert homelab["context"] and homelab["progress"]["milestones_total"] == 2


def test_cli_token_has(tmp_path: Path, settings: Any) -> None:
    config = tmp_path / "core.toml"
    config.write_text(
        f'secrets_dir = "{tmp_path}"\n[database]\npath = "{settings.database.path}"\n'
        '[[nodes]]\nname = "backend"\nlabel = "B"\nrole = "backend"\n'
    )
    assert admin(["--config", str(config), "token-create", "mcp", "--scopes", "tasks:read", "--raw"]) == 0
    assert admin(["--config", str(config), "token-has", "mcp", "--scopes", "tasks:read"]) == 0
    assert admin(["--config", str(config), "token-has", "mcp", "--scopes", "tasks:read,projects:read"]) == 1
    assert admin(["--config", str(config), "token-has", "outro", "--scopes", "tasks:read"]) == 1


def test_today_is_home_timezone(db: Database) -> None:
    clock = FakeClock(datetime(2026, 3, 11, 1, 30, tzinfo=UTC))
    _, ws = _services(db, clock)
    assert ws.today() == date(2026, 3, 10)
