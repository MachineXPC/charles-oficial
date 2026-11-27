from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from charles_core import bootstrap
from charles_core.api.app import create_app
from charles_core.config import Settings
from charles_core.infrastructure.security import Argon2Hasher
from charles_mcp.server import CharlesApi, build_server

ALL = ["status:read", "network:read", "tasks:read", "tasks:write", "services:restart"]


@pytest.fixture
def container(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> bootstrap.Container:
    monkeypatch.setattr(bootstrap, "Argon2Hasher", lambda: Argon2Hasher(memory_kib=1024))
    settings = Settings.model_validate(
        {
            "demo": {"enabled": True},
            "database": {"path": str(tmp_path / "c.db")},
            "server": {"web_dir": str(tmp_path)},
            "nodes": [
                {"name": "backend", "label": "Pi Backend", "role": "backend"},
                {"name": "display", "label": "Pi Display", "role": "display"},
                {"name": "storage", "label": "Storage", "role": "storage"},
            ],
            "volumes": [{"name": "Dados", "node": "storage", "mountpoint": "/srv/data"}],
        }
    )
    return bootstrap.build_container(settings)


def server_for(container: bootstrap.Container, scopes: list[str], name: str = "mcp"):  # type: ignore[no-untyped-def]
    token, _ = container.auth.create_token(name, scopes, None)
    transport = httpx.ASGITransport(app=create_app(container))
    return build_server(CharlesApi("http://charles", token, transport=transport))


async def text(server, tool: str, args: dict | None = None) -> str:  # type: ignore[no-untyped-def, type-arg]
    result = await server.call_tool(tool, args or {})
    assert not result.is_error
    return str(result.content[0].text)


async def test_tool_catalog_has_no_dangerous_tools(container: bootstrap.Container) -> None:
    server = server_for(container, ALL)
    tools = {t.name: t for t in await server.list_tools()}
    assert set(tools) == {
        "charles_status",
        "charles_node_history",
        "charles_internet",
        "charles_network",
        "charles_storage",
        "charles_list_tasks",
        "charles_create_task",
        "charles_update_task",
        "charles_move_task",
        "charles_complete_task",
        "charles_services",
        "charles_restart_service",
    }
    assert tools["charles_status"].annotations.read_only_hint is True
    assert tools["charles_create_task"].annotations.destructive_hint is False


async def test_read_tools(container: bootstrap.Container) -> None:
    server = server_for(container, ALL)
    status = await text(server, "charles_status")
    assert "Saúde geral" in status and "Pi Backend" in status and "MODO DEMO" in status
    network = await text(server, "charles_network")
    assert "Destinos mais usados" in network and "Anthropic" in network
    storage = await text(server, "charles_storage")
    assert "Backup: ok" in storage and "Drive pessoal ainda não configurado" in storage
    assert "Repo" not in storage and "Gitea" not in storage


async def test_task_tools_respect_focus_limit(container: bootstrap.Container) -> None:
    server = server_for(container, ALL)
    created = await text(server, "charles_create_task", {"title": "Revisar backup", "column": "doing"})
    assert "criada em 'Fazendo'" in created
    with pytest.raises(ToolError, match="limite"):
        await server.call_tool("charles_create_task", {"title": "Mais uma", "column": "doing"})
    task_id = int(created.split("#")[1].split()[0])
    assert "concluída" in await text(server, "charles_complete_task", {"task_id": task_id})
    listing = await text(server, "charles_list_tasks", {"column": "done"})
    assert "Revisar backup" in listing


async def test_scopes_are_enforced_by_the_core(container: bootstrap.Container) -> None:
    server = server_for(container, ["status:read"], name="somente-leitura")
    await text(server, "charles_status")
    with pytest.raises(ToolError, match="403"):
        await server.call_tool("charles_create_task", {"title": "não deveria"})
    with pytest.raises(ToolError, match="403"):
        await server.call_tool("charles_network", {})


async def test_invalid_arguments_are_rejected_before_reaching_the_api(container: bootstrap.Container) -> None:
    server = server_for(container, ALL)
    with pytest.raises(ToolError):
        await server.call_tool("charles_move_task", {"task_id": 1, "column": "lixeira"})


async def test_revoked_token(container: bootstrap.Container) -> None:
    server = server_for(container, ALL)
    container.auth.revoke_token("mcp")
    with pytest.raises(ToolError, match="401"):
        await server.call_tool("charles_status", {})


async def test_projects_and_due_dates_through_mcp(container: bootstrap.Container) -> None:
    server = server_for(container, ALL)
    created = await text(
        server, "charles_create_task", {"title": "Prova de SO", "project": "ADS", "due_date": "2026-12-01"}
    )
    task_id = int(created.split("#")[1].split()[0])
    assert "projeto ADS" in created
    listing = await text(server, "charles_list_tasks", {"project": "ADS"})
    assert "Prova de SO" in listing and "prazo 2026-12-01" in listing
    updated = await text(server, "charles_update_task", {"task_id": task_id, "project": "", "priority": "high"})
    assert "(ADS)" not in updated and "[high]" in updated
    with pytest.raises(ToolError, match="Nada para mudar"):
        await server.call_tool("charles_update_task", {"task_id": task_id})
    with pytest.raises(ToolError, match="due_date"):
        await server.call_tool("charles_create_task", {"title": "x", "due_date": "amanhã"})


async def test_node_history_tool(container: bootstrap.Container) -> None:
    server = server_for(container, ALL)
    out = await text(server, "charles_node_history", {"node": "display", "hours": 24})
    assert "Pi Display — últimas 24 h" in out and "Temperatura: mín" in out and "máx" in out
    with pytest.raises(ToolError):
        await server.call_tool("charles_node_history", {"node": "../etc", "hours": 24})


async def test_service_tools(container: bootstrap.Container) -> None:
    server = server_for(container, ALL)
    listing = await text(server, "charles_services")
    assert "Terminal web [terminal]: ativo" in listing and "só uma pessoa" in listing
    assert "Reiniciando" in await text(server, "charles_restart_service", {"service": "terminal"})
    with pytest.raises(ToolError):
        await server.call_tool("charles_restart_service", {"service": "claude"})  # nem aparece como opção
    with pytest.raises(ToolError, match="429"):
        await server.call_tool("charles_restart_service", {"service": "terminal"})


async def test_restart_needs_scope(container: bootstrap.Container) -> None:
    server = server_for(container, ["status:read"], name="so-leitura")
    with pytest.raises(ToolError, match="403"):
        await server.call_tool("charles_restart_service", {"service": "sonda"})


async def test_internet_tool(container: bootstrap.Container) -> None:
    server = server_for(container, ["status:read"], name="leitura")  # só status: é o suficiente
    out = await text(server, "charles_internet")
    assert out.startswith("Internet: Internet OK")
    assert "Roteador (ping, casa" in out and "DNS do roteador (DNS, casa" in out
    assert "Últimos 24 h:" in out and "2 queda(s), 8 min fora" in out and "→" in out
    week = await text(server, "charles_internet", {"hours": 168})
    assert "Últimos 7 dias:" in week and "4 queda(s)" in week
    with pytest.raises(ToolError):
        await server.call_tool("charles_internet", {"hours": 3})
