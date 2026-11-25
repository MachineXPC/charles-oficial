"""Reinício de serviços: lista fechada, escopos, intervalo mínimo, auditoria e regra do polkit."""

from __future__ import annotations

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
from charles_core.domain.errors import NotFoundError, PermissionDeniedError, RateLimitedError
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
