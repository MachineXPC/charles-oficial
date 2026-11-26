"""Servidor MCP (stdio) que o Claude Code inicia no Pi Backend.

Ele fala com a API do Charles usando um token com escopos mínimos
(status:read, network:read, tasks:read, tasks:write). Não existe ferramenta para
terminal, usuários, tokens ou para apagar tarefas — mesmo que o Claude seja
enganado por um texto malicioso (prompt injection), o estrago possível é pequeno.
"""

from __future__ import annotations

import logging
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlencode

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

Coluna = Literal["someday", "next", "doing", "done"]
Prioridade = Literal["low", "normal", "high", "urgent"]

COLUMN_LABEL = {"someday": "Algum dia", "next": "Próximo", "doing": "Fazendo", "done": "Feito"}
LEVEL_LABEL = {"ok": "OK", "warning": "ATENÇÃO", "critical": "CRÍTICO", "unknown": "DESCONHECIDO"}

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)
# Reiniciar interrompe o serviço por alguns segundos: não apaga nada, mas não é "só leitura".
RESTART = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=False)

INSTRUCTIONS = (
    "Ferramentas do Charles V1, o painel do homelab do Daniel (2 Raspberry Pi 3B + mini PC). "
    "Use-as para responder sobre a saúde dos nós, alertas, rede, armazenamento e para organizar "
    "as tarefas pessoais no kanban (Algum dia → Próximo → Fazendo → Feito). "
    "A coluna 'Fazendo' tem limite de tarefas simultâneas para manter o foco: respeite a recusa "
    "e sugira concluir ou devolver uma tarefa antes de começar outra."
)


class CharlesApi:
    def __init__(self, base_url: str, token: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._base = base_url.rstrip("/")
        self._token = token
        self._transport = transport

    @classmethod
    def from_env(cls) -> CharlesApi:
        url = os.environ.get("CHARLES_API_URL", "http://127.0.0.1:8700")
        token_file = Path(os.environ.get("CHARLES_TOKEN_FILE", "~/.config/charles/mcp.token")).expanduser()
        try:
            token = token_file.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise SystemExit(f"charles-mcp: não consegui ler o token em {token_file}: {exc}") from exc
        if token_file.stat().st_mode & 0o077:
            print(
                f"charles-mcp: AVISO: {token_file} pode ser lido por outros usuários (use chmod 600)", file=sys.stderr
            )
        return cls(url, token)

    async def request(self, method: str, path: str, json: dict[str, Any] | None = None) -> Any:
        async with httpx.AsyncClient(
            base_url=self._base,
            transport=self._transport,
            timeout=10.0,
            trust_env=False,
            headers={"Authorization": f"Bearer {self._token}", "User-Agent": "charles-mcp/1.0"},
        ) as client:
            try:
                resp = await client.request(method, path, json=json)
            except httpx.HTTPError as exc:
                raise ToolError(f"Charles Core inacessível ({type(exc).__name__}). O serviço está rodando?") from exc
        if resp.status_code >= 400:
            try:
                message = resp.json().get("message", resp.text)
            except ValueError:
                message = resp.text
            raise ToolError(f"Charles recusou ({resp.status_code}): {message}")
        return resp.json() if resp.content else None


def _ago(raw: str | None) -> str:
    if not raw:
        return "-"
    seconds = int((datetime.now(UTC) - datetime.fromisoformat(raw)).total_seconds())
    if seconds < 3600:
        return f"há {max(1, seconds // 60)} min"
    if seconds < 86400:
        return f"há {seconds // 3600} h"
    return f"há {seconds // 86400} dia(s)"


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{value:.0f}%"


def _fmt_bytes(value: float | None) -> str:
    if value is None:
        return "-"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(value) < 1024:
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} PB"


def format_overview(data: dict[str, Any]) -> str:
    lines = [f"Saúde geral: {LEVEL_LABEL.get(data['health']['level'], '?')}"]
    lines += [f"  - {r}" for r in data["health"]["reasons"]]
    for n in data["nodes"]:
        state = {True: "online", False: "FORA DO AR", None: "sem dados"}[n["online"]]
        temp = "-" if n["temperature_celsius"] is None else f"{n['temperature_celsius']:.0f}°C"
        lines.append(
            f"{n['label']} ({n['name']}): {state}; CPU {_pct(n['cpu_percent'])}, RAM {_pct(n['memory_percent'])},"
            f" disco {_pct(n['disk_percent'])}, temp {temp}"
            + (f", {n['upgrades_pending']} atualização(ões) pendente(s)" if n.get("upgrades_pending") else "")
        )
    assistant = data["assistant"]
    running = {True: "rodando", False: "PARADO", None: "desconhecido"}[assistant["running"]]
    lines.append(
        f"Sessão do Claude: {running}" + (f" (desde {_ago(assistant['since'])})" if assistant["since"] else "")
    )
    if data["alerts"]:
        lines.append("Alertas ativos:")
        lines += [f"  - [{a['severity']}] {a['summary']} ({_ago(a['active_since'])})" for a in data["alerts"]]
    else:
        lines.append("Nenhum alerta ativo.")
    degraded = [s for s in data.get("sources", []) if not s["ok"]]
    if degraded:
        lines.append("Fontes com problema: " + ", ".join(f"{s['name']} ({s['detail']})" for s in degraded))
    if data.get("demo"):
        lines.append("(Atenção: o Charles está em MODO DEMO — dados sintéticos.)")
    return "\n".join(lines)


DUE_LABEL = {"overdue": "ATRASADA", "today": "vence hoje", "soon": "vence em breve"}


def _task_line(t: dict[str, Any]) -> str:
    parts = [f"  #{t['id']}"]
    if t["priority"] != "normal":
        parts.append(f"[{t['priority']}]")
    if t.get("project"):
        parts.append(f"({t['project']})")
    parts.append(t["title"])
    if t.get("due_date"):
        state = DUE_LABEL.get(t.get("due_state") or "", "")
        parts.append(f"— prazo {t['due_date']}" + (f" {state}" if state else ""))
    return " ".join(parts)


def format_tasks(data: dict[str, Any]) -> str:
    tasks = data["tasks"]
    if not tasks:
        return "Nenhuma tarefa."
    doing = sum(1 for t in tasks if t["column"] == "doing")
    lines = [f"Hoje: {data.get('today', '?')} · limite de foco ('Fazendo'): {doing}/{data['wip_limit']}"]
    if data.get("overdue"):
        lines.append(f"Tarefas atrasadas: {data['overdue']}")
    if data.get("projects"):
        lines.append("Projetos: " + ", ".join(f"{p['name']} ({p['open']} abertas)" for p in data["projects"]))
    for column in ("doing", "next", "someday", "done"):
        items = [t for t in tasks if t["column"] == column]
        if not items:
            continue
        lines.append(f"{COLUMN_LABEL[column]}:")
        lines += [_task_line(t) for t in items[:30]]
    return "\n".join(lines)


def _status_tools(server: MCPServer, api: CharlesApi) -> None:
    @server.tool(annotations=READ_ONLY)
    async def charles_status() -> str:
        """Saúde geral do homelab: estado de cada nó (CPU, RAM, disco, temperatura), sessão do Claude e alertas."""
        return format_overview(await api.request("GET", "/api/v1/overview"))

    @server.tool(annotations=READ_ONLY)
    async def charles_node_history(
        node: Literal["backend", "display", "storage"], hours: Literal[6, 24, 168] = 24
    ) -> str:
        """Histórico de um nó (CPU, RAM, temperatura e rede): mínimo, média, pico (com horário) e valor atual.
        Use para responder 'desde quando está quente/lento?'. hours: 6, 24 ou 168 (7 dias)."""
        return format_history(await api.request("GET", f"/api/v1/nodes/{node}/history?hours={int(hours)}"))

    @server.tool(annotations=READ_ONLY)
    async def charles_internet(hours: Literal[24, 168] = 24) -> str:
        """Internet de casa agora (diagnóstico: ok, lenta, instável, só DNS, operadora fora ou rede local fora),
        cada teste (roteador, ping lá fora, HTTPS, DNS) e as quedas do período. hours: 24 ou 168 (7 dias)."""
        return format_internet(await api.request("GET", f"/api/v1/internet?hours={int(hours)}"))

    @server.tool(annotations=READ_ONLY)
    async def charles_network() -> str:
        """Para onde os nós estão se conectando (com país/organização) e IPs bloqueados pelo fail2ban."""
        data = await api.request("GET", "/api/v1/network")
        lines = ["Destinos mais usados:"]
        for d in data["destinations"][:15]:
            loc = d["location"] or {}
            place = ", ".join(x for x in (loc.get("org"), loc.get("city"), loc.get("country")) if x) or d["scope"]
            lines.append(f"  - {d['ip']} ({place}) — nós: {', '.join(d['nodes'])}; conexões: {d['connections']}")
        if data["threats"]:
            lines.append("Bloqueios recentes (fail2ban):")
            lines += [
                f"  - {t['ip']} [{t['jail']}] em {t['node']} {_ago(t['banned_at'])}" for t in data["threats"][:15]
            ]
        else:
            lines.append("Nenhum bloqueio recente.")
        if data["failed_nodes"]:
            lines.append("Agentes sem resposta: " + ", ".join(data["failed_nodes"]))
        return "\n".join(lines)

    @server.tool(annotations=READ_ONLY)
    async def charles_storage() -> str:
        """Uso dos discos (sistema, dados, backup) e estado do último backup."""
        data = await api.request("GET", "/api/v1/storage")
        lines = []
        for v in data["volumes"]:
            lines.append(
                f"{v['name']} ({v['node']}:{v['mountpoint']}): {_pct(v['used_percent'])} usado"
                f" de {_fmt_bytes(v['size_bytes'])}"
            )
        backup = data["backup"]
        state = BACKUP_LABEL.get(backup["state"], backup["state"])
        lines.append(f"Backup: {state} (último backup completo {_ago(backup['last_success_at'])})")
        if not data["drive_configured"]:
            lines.append("Drive pessoal ainda não configurado.")
        return "\n".join(lines)


def _ms(value: float | None) -> str:
    return "—" if value is None else f"{value:.0f} ms"


def format_internet(data: dict[str, Any]) -> str:
    u = data["uptime"]
    lines = [f"Internet: {data['title']} — {data['detail']}"]
    if data["latency_ms"] is not None:
        loss = "" if data["loss_pct"] is None else f", perda {data['loss_pct']:.0f}% (10 min)"
        lines.append(f"Latência lá fora: {_ms(data['latency_ms'])}{loss}")
    lines.append("Testes:")
    for p in data["probes"]:
        where = "casa" if p["kind"] == "lan" else "lá fora"
        state = f"ok, {_ms(p['latency_ms'])}" if p["up"] else "FALHOU"
        lines.append(f"  - {p['name']} ({p['method_label']}, {where}, {p['target']}): {state}")
    period = "24 h" if data["hours"] <= 24 else "7 dias"
    if u["availability_pct"] is None:
        lines.append(f"Últimos {period}: sem dados.")
        return "\n".join(lines)
    lines.append(
        f"Últimos {period}: {u['availability_pct']:.2f}% no ar, "
        f"{u['outage_count']} queda(s), {u['down_minutes']} min fora."
    )
    for o in u["outages"][:10]:
        start = datetime.fromisoformat(o["start"]).astimezone().strftime("%d/%m %H:%M")
        end = datetime.fromisoformat(o["end"]).astimezone().strftime("%H:%M") if o["end"] else "ainda fora"
        lines.append(f"  - {start} → {end} ({o['minutes']} min)")
    return "\n".join(lines)


def format_history(data: dict[str, Any]) -> str:
    labels = {
        "cpu": ("CPU", _pct),
        "memory": ("RAM", _pct),
        "temperature": ("Temperatura", lambda v: f"{v:.0f}°C"),
        "rx": ("Rede recebida", lambda v: f"{_fmt_bytes(v)}/s"),
        "tx": ("Rede enviada", lambda v: f"{_fmt_bytes(v)}/s"),
    }
    lines = [f"{data['label']} — últimas {data['hours']} h (um ponto a cada {data['step_seconds'] // 60} min):"]
    for key, (label, fmt) in labels.items():
        points = data["series"].get(key) or []
        if not points:
            lines.append(f"  {label}: sem dados")
            continue
        values = [v for _, v in points]
        peak_ts, peak = max(points, key=lambda p: p[1])
        when = datetime.fromtimestamp(peak_ts, UTC).astimezone().strftime("%d/%m %H:%M")
        lines.append(
            f"  {label}: mín {fmt(min(values))}, média {fmt(sum(values) / len(values))}, "
            f"máx {fmt(peak)} em {when}; agora {fmt(values[-1])}"
        )
    return "\n".join(lines)


def _task_tools(server: MCPServer, api: CharlesApi) -> None:
    @server.tool(annotations=READ_ONLY)
    async def charles_list_tasks(column: Coluna | None = None, project: str | None = None) -> str:
        """Lista as tarefas do kanban, com projeto e prazo. column: someday (Algum dia), next (Próximo),
        doing (Fazendo), done (Feito). project: filtra por projeto (ex.: Homelab, ADS, Trabalho)."""
        params = {k: v for k, v in {"column": column, "project": project}.items() if v}
        path = "/api/v1/tasks" + (f"?{urlencode(params)}" if params else "")
        return format_tasks(await api.request("GET", path))

    @server.tool(annotations=WRITE)
    async def charles_create_task(
        title: str,
        column: Coluna = "next",
        priority: Prioridade = "normal",
        notes: str = "",
        project: str | None = None,
        due_date: str | None = None,
    ) -> str:
        """Cria uma tarefa no kanban. Use 'someday' para ideias sem prazo e 'next' para o que vem a seguir.
        project: rótulo curto do projeto (ex.: Homelab, ADS, Trabalho). due_date: prazo no formato AAAA-MM-DD."""
        body: dict[str, Any] = {"title": title, "column": column, "priority": priority, "notes": notes}
        if project:
            body["project"] = project
        if due_date:
            body["due_date"] = due_date
        task = await api.request("POST", "/api/v1/tasks", body)
        extra = f" (projeto {task['project']})" if task.get("project") else ""
        return f"Tarefa #{task['id']} criada em '{COLUMN_LABEL[task['column']]}'{extra}: {task['title']}"

    @server.tool(annotations=WRITE)
    async def charles_update_task(
        task_id: int,
        title: str | None = None,
        notes: str | None = None,
        priority: Prioridade | None = None,
        project: str | None = None,
        due_date: str | None = None,
    ) -> str:
        """Edita uma tarefa: só os campos informados mudam. Para tirar o projeto ou o prazo, envie "" (vazio).
        due_date no formato AAAA-MM-DD."""
        body: dict[str, Any] = {k: v for k, v in {"title": title, "notes": notes, "priority": priority}.items() if v}
        if project is not None:
            body["project"] = project or None
        if due_date is not None:
            body["due_date"] = due_date or None
        if not body:
            raise ToolError("Nada para mudar: informe pelo menos um campo.")
        task = await api.request("PATCH", f"/api/v1/tasks/{int(task_id)}", body)
        return "Tarefa atualizada:\n" + _task_line(task)

    @server.tool(annotations=WRITE)
    async def charles_move_task(task_id: int, column: Coluna) -> str:
        """Move uma tarefa de coluna (ex.: começar = 'doing', concluir = 'done', adiar = 'someday')."""
        task = await api.request("POST", f"/api/v1/tasks/{int(task_id)}/move", {"column": column})
        return f"Tarefa #{task['id']} agora está em '{COLUMN_LABEL[task['column']]}'."

    @server.tool(annotations=WRITE)
    async def charles_complete_task(task_id: int) -> str:
        """Marca uma tarefa como concluída (coluna 'Feito')."""
        task = await api.request("POST", f"/api/v1/tasks/{int(task_id)}/move", {"column": "done"})
        return f"Tarefa #{task['id']} concluída: {task['title']}"


BACKUP_LABEL = {
    "ok": "ok",
    "stale": "ATRASADO",
    "failed": "FALHOU",
    "partial": "PARCIAL (faltou o banco do Core ou outro item obrigatório)",
    "unknown": "sem informação",
}
STATE_LABEL = {"active": "ativo", "activating": "iniciando", "failed": "FALHOU", "inactive": "parado"}


def _ops_tools(server: MCPServer, api: CharlesApi) -> None:
    @server.tool(annotations=READ_ONLY)
    async def charles_services() -> str:
        """Estado dos serviços do Charles no Pi Backend (sessão do Claude, terminal, agente, Core)."""
        data = await api.request("GET", "/api/v1/services")
        lines = []
        for svc in data["services"]:
            state = STATE_LABEL.get(svc["state"], svc["state"])
            since = f", desde {_ago(svc['since'])}" if svc["since"] else ""
            note = "" if svc["claude_can_restart"] else " (só uma pessoa pode reiniciar, pelo painel)"
            lines.append(f"- {svc['label']} [{svc['key']}]: {state}{since}{note}")
        if not data["enabled"]:
            lines.append("Reinícios estão desativados na configuração.")
        return "\n".join(lines)

    @server.tool(annotations=RESTART)
    async def charles_restart_service(service: Literal["terminal", "agent", "core"]) -> str:
        """Reinicia um serviço do Charles quando ele estiver travado ou falhando (no máximo 1x por minuto).
        terminal = terminal web do painel; agent = coleta de conexões; core = API e painel (alguns segundos fora).
        Confirme com o usuário antes de reiniciar o core."""
        result = await api.request("POST", f"/api/v1/services/{service}/restart")
        return str(result["message"])


def build_server(api: CharlesApi) -> MCPServer:
    server: MCPServer = MCPServer(name="charles", title="Charles V1", version="1.0.0", instructions=INSTRUCTIONS)
    _status_tools(server, api)
    _task_tools(server, api)
    _ops_tools(server, api)
    return server


def main() -> None:
    # Cada consulta HTTP no log só polui a saída que o Claude Code guarda.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    build_server(CharlesApi.from_env()).run()


if __name__ == "__main__":
    main()
