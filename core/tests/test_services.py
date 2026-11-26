"""Reinício de serviços: lista fechada, escopos, intervalo mínimo, auditoria e regra do polkit."""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
from typing import Any

import pytest
from core_helpers import ORIGIN, REPO_ROOT, FakeClock, login

from charles_core.application.cache import AsyncTTLCache
from charles_core.application.services import ServiceControl
from charles_core.domain.auth import Principal, Scope
from charles_core.domain.errors import (
    NotFoundError,
    PermissionDeniedError,
    RateLimitedError,
    ServiceUnavailableError,
    UpstreamUnavailableError,
)
from charles_core.domain.services import CATALOG, ServiceState, ServiceStatus
from charles_core.infrastructure.db import Database
from charles_core.infrastructure.repositories import SqliteAuditLog
from charles_core.infrastructure.systemd import parse_show

H = {"Origin": ORIGIN}
RULES = REPO_ROOT / "deploy/backend/polkit-50-charles.rules"
PERSON = Principal(kind="session", subject="user:1", scopes=frozenset(Scope))
CLAUDE = Principal(kind="token", subject="token:claude-mcp", scopes=frozenset({Scope.SERVICES_RESTART}))


class FakeManager:
    def __init__(self) -> None:
        self.restarted: list[str] = []

    async def status(self, units: list[str]) -> dict[str, ServiceStatus]:
        return {s.unit: ServiceStatus(s, ServiceState.ACTIVE) for s in CATALOG if s.unit in units}

    async def restart(self, unit: str) -> None:
        self.restarted.append(unit)


@pytest.fixture
def control(db: Database, clock: FakeClock) -> tuple[ServiceControl, FakeManager, list[float]]:
    manager = FakeManager()
    now = [1000.0]
    svc = ServiceControl(manager, SqliteAuditLog(db), clock, AsyncTTLCache(), monotonic=lambda: now[0])
    return svc, manager, now


async def test_restart_rules(control: tuple[ServiceControl, FakeManager, list[float]], db: Database) -> None:
    svc, manager, now = control
    await svc.restart("terminal", PERSON, "192.168.1.5")
    assert manager.restarted == ["charles-ttyd.service"]
    with pytest.raises(RateLimitedError):
        await svc.restart("terminal", PERSON, "192.168.1.5")  # intervalo mínimo
    now[0] += 61
    await svc.restart("terminal", CLAUDE, None)
    with pytest.raises(PermissionDeniedError, match="por uma pessoa"):
        await svc.restart("claude", CLAUDE, None)  # o Claude não derruba a própria sessão
    with pytest.raises(NotFoundError):
        await svc.restart("ssh", PERSON, None)  # fora da lista
    audit = SqliteAuditLog(db).recent(10)
    assert [e.event for e in audit].count("service_restart") == 2
    assert "token:claude-mcp" in audit[0].detail


async def test_disabled_actions(control: tuple[ServiceControl, FakeManager, list[float]]) -> None:
    svc, manager, _ = control
    svc.enabled = False
    with pytest.raises(PermissionDeniedError, match="desativadas"):
        await svc.restart("core", PERSON, None)
    assert manager.restarted == []


def test_parse_systemctl_show() -> None:
    out = (
        "Id=charles-ttyd.service\nActiveState=active\nSubState=running\nActiveEnterTimestamp=@1700000000\n"
        "NRestarts=2\n\nId=charles-agent.service\nActiveState=failed\nSubState=failed\nActiveEnterTimestamp=\n"
        "NRestarts=\n\nId=sshd.service\nActiveState=active\n"
    )
    parsed = parse_show(out)
    assert parsed["charles-ttyd.service"].restarts == 2 and parsed["charles-ttyd.service"].healthy
    assert parsed["charles-agent.service"].state is ServiceState.FAILED
    assert "sshd.service" not in parsed  # só units da lista


def test_polkit_list_matches_catalog() -> None:
    units = set(re.findall(r'"(charles-[a-z-]+\.service)"', RULES.read_text()))
    assert units == {s.unit for s in CATALOG}


@pytest.mark.skipif(shutil.which("node") is None, reason="node não instalado")
def test_polkit_rule_logic() -> None:
    harness = f"""
    let rule;
    const polkit = {{ Result: {{ YES: "yes", NOT_HANDLED: "nh" }}, addRule(f) {{ rule = f; }} }};
    eval({json.dumps(RULES.read_text())});
    const ask = (user, unit, verb, id = "org.freedesktop.systemd1.manage-units") =>
      rule({{ id, lookup: (k) => (k === "unit" ? unit : verb) }}, {{ user }});
    console.log(JSON.stringify([
      ask("charles-core", "charles-ttyd.service", "restart"),
      ask("charles-core", "charles-ttyd.service", "stop"),
      ask("charles-core", "ssh.service", "restart"),
      ask("charles", "charles-ttyd.service", "restart"),
      ask("charles-core", "charles-core.service", "restart", "org.freedesktop.login1.reboot"),
    ]));
    """
    result = subprocess.run(["node", "-e", harness], capture_output=True, text=True, check=True)
    assert json.loads(result.stdout) == ["yes", "nh", "nh", "nh", "nh"]


def test_services_api(client: Any) -> None:
    login(client)
    data = client.get("/api/v1/services").json()
    assert data["enabled"] is True and {s["key"] for s in data["services"]} == {"claude", "terminal", "agent", "core"}
    ok = client.post("/api/v1/services/terminal/restart", headers=H)
    assert ok.status_code == 202 and "Terminal" in ok.json()["message"]
    assert client.post("/api/v1/services/terminal/restart", headers=H).status_code == 429
    assert client.post("/api/v1/services/rm-rf/restart", headers=H).status_code == 422
    assert client.post("/api/v1/services/terminal/restart").status_code == 403  # sem Origin (CSRF)

    client.post("/api/v1/auth/lock", headers=H)
    assert client.post("/api/v1/services/agent/restart", headers=H).status_code == 423  # bloqueado
    assert client.get("/api/v1/services").status_code == 200  # status continua visível


def test_token_without_scope_cannot_restart(client: Any) -> None:
    token, _ = client.container.auth.create_token("leitura", ["status:read"], None)
    resp = client.post("/api/v1/services/agent/restart", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403


# ------------------------------------------------------------------ resultado real do reinício
class ScriptedManager:
    """Gerenciador que aceita, recusa (polkit) ou trava (systemd), com uma pausa opcional."""

    def __init__(self, behavior: str = "accept", delay: float = 0.0) -> None:
        self.behavior = behavior
        self.delay = delay
        self.calls: list[str] = []

    async def status(self, units: list[str]) -> dict[str, ServiceStatus]:
        return {s.unit: ServiceStatus(s, ServiceState.ACTIVE) for s in CATALOG if s.unit in units}

    async def restart(self, unit: str) -> None:
        self.calls.append(unit)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.behavior == "refuse":
            raise PermissionDeniedError("O sistema recusou o reinício: confira a regra do polkit.")
        if self.behavior == "timeout":
            raise UpstreamUnavailableError("systemd", "systemctl não respondeu")


def make_control(db: Database, clock: FakeClock, manager: Any, now: list[float]) -> ServiceControl:
    return ServiceControl(
        manager, SqliteAuditLog(db), clock, AsyncTTLCache(), monotonic=lambda: now[0], self_restart_delay=0.01
    )


def events(db: Database) -> list[str]:
    return [e.event for e in reversed(SqliteAuditLog(db).recent(50))]


async def test_accepted_restart_is_audited_after_acceptance(db: Database, clock: FakeClock) -> None:
    now = [100.0]
    svc = make_control(db, clock, ScriptedManager(), now)
    result = await svc.restart("terminal", PERSON, "192.168.1.5")
    assert result.outcome.value == "accepted" and "aceito" in result.message
    assert events(db) == ["service_restart"]
    assert "aceito pelo systemd" in SqliteAuditLog(db).recent(1)[0].detail


@pytest.mark.parametrize(
    ("behavior", "error"), [("refuse", PermissionDeniedError), ("timeout", ServiceUnavailableError)]
)
async def test_failed_restart_does_not_hold_cooldown(
    db: Database, clock: FakeClock, behavior: str, error: type[Exception]
) -> None:
    now = [100.0]
    manager = ScriptedManager(behavior)
    svc = make_control(db, clock, manager, now)
    with pytest.raises(error):
        await svc.restart("agent", PERSON, None)
    assert events(db) == ["service_restart_failed"]  # nunca "service_restart"
    with pytest.raises(RateLimitedError, match="falhou há instantes"):
        await svc.restart("agent", PERSON, None)  # espera curta contra rajada...
    now[0] += 11  # ...de 10 s, não o intervalo de 60 s de um sucesso
    manager.behavior = "accept"
    assert (await svc.restart("agent", PERSON, None)).outcome.value == "accepted"
    assert events(db) == ["service_restart_failed", "service_restart"]


async def test_cooldown_after_success(db: Database, clock: FakeClock) -> None:
    now = [100.0]
    svc = make_control(db, clock, ScriptedManager(), now)
    await svc.restart("terminal", PERSON, None)
    with pytest.raises(RateLimitedError, match="há pouco"):
        await svc.restart("terminal", PERSON, None)
    now[0] += 61
    await svc.restart("terminal", PERSON, None)


async def test_concurrent_requests_restart_once(db: Database, clock: FakeClock) -> None:
    now = [100.0]
    manager = ScriptedManager(delay=0.05)
    svc = make_control(db, clock, manager, now)
    results = await asyncio.gather(*(svc.restart("terminal", PERSON, None) for _ in range(5)), return_exceptions=True)
    assert sum(not isinstance(r, BaseException) for r in results) == 1
    assert all(isinstance(r, RateLimitedError) for r in results if isinstance(r, BaseException))
    assert manager.calls == ["charles-ttyd.service"]


async def test_core_self_restart_is_scheduled_and_failure_is_reported(db: Database, clock: FakeClock) -> None:
    now = [100.0]
    manager = ScriptedManager("refuse")
    svc = make_control(db, clock, manager, now)
    result = await svc.restart("core", PERSON, None)
    assert result.outcome.value == "scheduled" and manager.calls == []  # ainda não: responde primeiro
    with pytest.raises(RateLimitedError, match="em andamento"):
        await svc.restart("core", PERSON, None)
    await asyncio.sleep(0.05)  # o pedido em segundo plano sai e é recusado
    assert manager.calls == ["charles-core.service"]
    assert events(db) == ["service_restart_scheduled", "service_restart_failed"]
    now[0] += 11  # recusa libera o intervalo de 60 s (só sobra a espera curta)
    manager.behavior = "accept"
    assert (await svc.restart("core", PERSON, None)).outcome.value == "scheduled"


async def test_systemd_manager_with_fake_systemctl(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from charles_core.infrastructure import systemd

    fake = tmp_path / "systemctl"
    fake.write_text(
        "#!/bin/sh\n"
        'case "$3" in\n'
        "  charles-ttyd.service) exit 0 ;;\n"
        '  charles-agent.service) echo "Failed to restart: Access denied" ; exit 1 ;;\n'
        "  charles-claude.service) sleep 5 ;;\n"
        "esac\n"
    )
    fake.chmod(0o755)
    monkeypatch.setattr(systemd, "SYSTEMCTL", str(fake))
    monkeypatch.setattr(systemd, "SYSTEMCTL_TIMEOUT", 0.5)
    manager = systemd.SystemdServiceManager()
    await manager.restart("charles-ttyd.service")
    with pytest.raises(PermissionDeniedError, match="polkit"):
        await manager.restart("charles-agent.service")
    with pytest.raises(UpstreamUnavailableError, match="não respondeu"):
        await manager.restart("charles-claude.service")
    with pytest.raises(PermissionDeniedError, match="fora da lista"):
        await manager.restart("ssh.service")


def test_restart_api_reports_outcome(client: Any) -> None:
    login(client)
    accepted = client.post("/api/v1/services/terminal/restart", headers=H).json()
    assert accepted["status"] == "accepted"
    scheduled = client.post("/api/v1/services/core/restart", headers=H).json()
    assert scheduled["status"] == "scheduled" and "volta sozinho" in scheduled["message"]
