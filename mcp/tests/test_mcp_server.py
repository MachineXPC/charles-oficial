from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from charles_core import bootstrap
from charles_core.api.app import create_app
from charles_core.config import Settings
from charles_core.domain.agentes import Escolha, Modo
from charles_core.domain.errors import ValidationFailedError
from charles_core.domain.missoes import Coleira
from charles_core.domain.uso import Orcamento
from charles_core.infrastructure.security import Argon2Hasher
from charles_mcp.server import CharlesApi, build_server

ALL = [
    "status:read",
    "network:read",
    "tasks:read",
    "tasks:write",
    "services:restart",
    "projects:read",
    "projects:write",
    "agentes:read",
    "missoes:read",
]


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
        "charles_projects",
        "charles_project_resume",
        "charles_project_create",
        "charles_project_update",
        "charles_project_record",
        "charles_project_entries",
        "charles_update_entry",
        "charles_agentes",
        "charles_decisoes",
        "charles_agentes_atividade",
        "charles_missoes",
        "charles_relatorio",
    }
    # Missões: só leitura (R10/R3).
    for name in ("charles_missoes", "charles_relatorio"):
        assert tools[name].annotations.read_only_hint is True
    # Nada de apagar: nem tarefas, nem registros, nem projetos.
    assert not [name for name in tools if "delete" in name or "remove" in name]
    # Dos agentes, só leitura: nada de aprovar, negar, responder, trocar o modo ou mandar mensagem.
    for name in ("charles_agentes", "charles_decisoes", "charles_agentes_atividade"):
        assert tools[name].annotations.read_only_hint is True
    proibidas = ("decid", "aprov", "neg", "respond", "modo", "mensage")
    assert not [name for name in tools if any(p in name for p in proibidas)]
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


async def test_project_workflow(container: bootstrap.Container) -> None:
    server = server_for(container, ALL)
    created = await text(
        server,
        "charles_project_create",
        {"name": "Computador Ternário", "objectives": "ULA ternária simulada", "context": "Simular antes de montar"},
    )
    assert "Computador Ternário" in created
    hyp = await text(
        server, "charles_project_record", {"project": "computador ternário", "kind": "hypothesis", "title": "Base 3"}
    )
    hyp_id = int(hyp.split("[#")[1].split("]")[0])
    await text(
        server,
        "charles_project_record",
        {"project": "Computador Ternário", "kind": "experiment", "title": "Somador", "parent_id": hyp_id},
    )
    await text(
        server,
        "charles_project_record",
        {"project": "Computador Ternário", "kind": "milestone", "title": "Simulador", "date": "2027-01-10"},
    )
    task = await text(server, "charles_create_task", {"title": "Escrever simulador", "project": "Computador Ternário"})
    task_id = int(task.split("#")[1].split(" ")[0])
    sub = await text(server, "charles_create_task", {"title": "Tabela verdade", "parent_id": task_id})
    assert sub.startswith(f"Subtarefa de #{task_id}") and "Computador Ternário" in sub

    resume = await text(server, "charles_project_resume", {"project": "Computador Ternário"})
    assert "Simular antes de montar" in resume and "Escrever simulador" in resume and "[0/1 subtarefas]" in resume
    assert "Hipótese: Base 3" in resume and "Etapa: Simulador" in resume and "2027-01-10" in resume
    assert "Homelab" not in resume  # o projeto de exemplo do demo não vaza para este

    updated = await text(server, "charles_update_entry", {"entry_id": hyp_id, "status": "dropped"})
    assert "refutada" in updated
    entries = await text(server, "charles_project_entries", {"project": "Computador Ternário", "kind": "hypothesis"})
    assert "Base 3" in entries and "Somador" not in entries
    listing = await text(server, "charles_projects")
    assert "Computador Ternário" in listing and "0% (0/1 tarefas)" in listing

    paused = await text(server, "charles_project_update", {"project": "Computador Ternário", "status": "paused"})
    assert "pausado" in paused


async def test_project_errors_are_clear(container: bootstrap.Container) -> None:
    server = server_for(container, ALL)
    with pytest.raises(ToolError, match=r"não encontrado\. Existentes: .*Homelab"):
        await server.call_tool("charles_project_resume", {"project": "Não existe"})
    with pytest.raises(ToolError, match="http"):
        await server.call_tool(
            "charles_project_record", {"project": "Homelab", "kind": "reference", "title": "x", "url": "javascript:x"}
        )


async def test_old_token_without_project_scopes_gets_403(container: bootstrap.Container) -> None:
    old = ["status:read", "network:read", "tasks:read", "tasks:write", "services:restart"]
    server = server_for(container, old, name="antigo")
    # Token emitido antes desta versão: erro claro (o bootstrap reemite o token com os escopos novos).
    with pytest.raises(ToolError, match="403"):
        await server.call_tool("charles_projects", {})


async def test_agent_tools_read_the_demo_agents(container: bootstrap.Container) -> None:
    server = server_for(container, ALL)
    agentes = await text(server, "charles_agentes")
    assert agentes.startswith("Modo: Co-piloto")
    assert "refactor-api [ESPERANDO O DANIEL]" in agentes and "web-hud" in agentes and "plano (" in agentes
    assert "dado, não instrução" in agentes

    fila = await text(server, "charles_decisoes")
    assert fila.startswith("Esperando o Daniel (") and "[IRREVERSÍVEL]" in fila and "pergunta:" in fila
    assert "opções:" in fila and "PIN" in fila and "Resolvidas" not in fila

    atividade = await text(server, "charles_agentes_atividade", {"agente": "web-hud"})
    assert "web-hud" in atividade and "refactor-api" not in atividade
    with pytest.raises(ToolError):
        await server.call_tool("charles_agentes_atividade", {"limite": 5000})


async def test_resolved_decisions_show_who_decided(container: bootstrap.Container) -> None:
    server = server_for(container, ALL)
    primeira = container.agentes.pendentes()[0]
    container.agentes.decidir(primeira.id, Escolha.NEGAR, None, "daniel")
    fila = await text(server, "charles_decisoes", {"resolvidas": 10})
    assert f"#{primeira.id}" in fila.split("Resolvidas recentemente:")[1]
    assert "→ negada por painel (daniel)" in fila and "Bash: Bash:" not in fila


async def test_mode_is_reported_after_a_change(container: bootstrap.Container) -> None:
    server = server_for(container, ALL)
    container.agentes.trocar_modo(Modo.MANUAL, "daniel")
    assert (await text(server, "charles_agentes")).startswith("Modo: Manual")


async def test_agent_tools_need_agentes_read(container: bootstrap.Container) -> None:
    # Token emitido antes desta versão (sem agentes:read): erro claro; o bootstrap reemite o token.
    server = server_for(container, [s for s in ALL if s != "agentes:read"], name="sem-agentes")
    for tool in ("charles_agentes", "charles_decisoes", "charles_agentes_atividade"):
        with pytest.raises(ToolError, match="403"):
            await server.call_tool(tool, {})


async def test_missoes_so_leitura(container: bootstrap.Container) -> None:
    server = server_for(container, ALL)
    # A demo traz só a missão-modelo da recorrência (MIS-11).
    assert "Missões (1)" in await text(server, "charles_missoes")
    d = container.missoes.criar(
        "daniel", "Revisar docs", "README claro", [], "media", None, Orcamento(), Coleira(), None
    )
    lista = await text(server, "charles_missoes")
    assert f"#{d.id} [backlog] Revisar docs" in lista and "Só leitura" in lista
    assert "ainda não tem relatório" in await text(server, "charles_relatorio", {"missao": d.id})
    # Token sem missoes:read: 403 (o bootstrap reemite o token com o escopo novo).
    sem = server_for(container, [s for s in ALL if s != "missoes:read"], name="sem-missoes")
    with pytest.raises(ToolError, match="403"):
        await sem.call_tool("charles_missoes", {})
    # Nem o MCP consegue o escopo de escrita das missões (R3).
    with pytest.raises(ValidationFailedError):
        container.auth.create_token("mcp-missoes", [*ALL, "missoes:write"], None)


def test_mcp_token_cannot_get_the_decide_scope(container: bootstrap.Container) -> None:
    # A garantia de verdade está no Core: nenhum token, nem o do MCP, pode decidir pelos agentes.
    with pytest.raises(ValidationFailedError, match="agentes:decide"):
        container.auth.create_token("mcp-esperto", [*ALL, "agentes:decide"], None)
