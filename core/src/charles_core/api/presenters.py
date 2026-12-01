"""Converte objetos de domínio em JSON. Campos explícitos: nada vaza sem querer."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from ..application.agentes import AgenteVisto, Painel
from ..application.tasks import TaskBoard
from ..application.workspace import ProjectBriefing, ProjectDetail, ProjectView
from ..domain.agentes import Atividade, Decisao, Mensagem, Resumo
from ..domain.internet import InternetReport
from ..domain.monitoring import Alert, AssistantStatus, Health, NodeHistory, NodeStatus, Overview
from ..domain.network import Destination, GeoLocation, NetworkPicture, Threat
from ..domain.projects import (
    ENTRY_KIND_LABEL,
    PROJECT_STATUS_LABEL,
    Activity,
    Entry,
    EntryKind,
    EntryStatus,
    Progress,
    Project,
    activity_label,
    entry_status_label,
)
from ..domain.services import ServiceStatus
from ..domain.storage import StorageSummary
from ..domain.tasks import Task, due_state


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _num(value: float | None, digits: int = 1) -> float | None:
    return None if value is None else round(value, digits)


def health(h: Health) -> dict[str, Any]:
    return {"level": h.level.value, "reasons": list(h.reasons)}


def node(s: NodeStatus) -> dict[str, Any]:
    m = s.metrics
    return {
        "name": s.info.name,
        "label": s.info.label,
        "role": s.info.role,
        "online": m.online,
        "health": health(s.health),
        "cpu_percent": _num(m.cpu_percent),
        "memory_percent": _num(m.memory_percent),
        "memory_total_bytes": _num(m.memory_total_bytes, 0),
        "temperature_celsius": _num(m.temperature_celsius),
        "disk_percent": _num(m.disk_percent),
        "uptime_seconds": _num(m.uptime_seconds, 0),
        "load1": _num(m.load1, 2),
        "net_rx_bytes_per_second": _num(m.net_rx_bytes_per_second, 0),
        "net_tx_bytes_per_second": _num(m.net_tx_bytes_per_second, 0),
        "under_voltage_now": m.under_voltage_now,
        "under_voltage_since_boot": m.under_voltage_since_boot,
        "throttled_now": m.throttled_now,
        "upgrades_pending": m.upgrades_pending,
        "reboot_required": m.reboot_required,
    }


def alert(a: Alert) -> dict[str, Any]:
    return {
        "name": a.name,
        "severity": a.severity.value,
        "summary": a.summary,
        "node": a.node,
        "active_since": iso(a.active_since),
    }


def assistant(a: AssistantStatus) -> dict[str, Any]:
    return {"running": a.running, "since": iso(a.since)}


def overview(o: Overview, demo: bool, thresholds: dict[str, float]) -> dict[str, Any]:
    return {
        "generated_at": iso(o.generated_at),
        "demo": demo,
        "thresholds": thresholds,
        "health": health(o.health),
        "nodes": [node(n) for n in o.nodes],
        "alerts": [alert(a) for a in o.alerts],
        "assistant": assistant(o.assistant),
        "sources": [{"name": s.name, "ok": s.ok, "detail": s.detail} for s in o.sources],
    }


def _geo(g: GeoLocation | None) -> dict[str, Any] | None:
    if g is None:
        return None
    return {
        "lat": round(g.latitude, 3),
        "lon": round(g.longitude, 3),
        "country_code": g.country_code,
        "country": g.country,
        "city": g.city,
        "org": g.organization,
    }


def destination(d: Destination) -> dict[str, Any]:
    return {
        "ip": d.ip,
        "scope": d.scope.value,
        "location": _geo(d.location),
        "nodes": list(d.nodes),
        "ports": list(d.ports),
        "connections": d.connections,
        "inbound": d.inbound,
    }


def threat(t: Threat) -> dict[str, Any]:
    return {
        "ip": t.ip,
        "scope": t.scope.value,
        "location": _geo(t.location),
        "jail": t.jail,
        "node": t.node,
        "banned_at": iso(t.banned_at),
    }


def network(p: NetworkPicture) -> dict[str, Any]:
    return {
        "generated_at": iso(p.generated_at),
        "home": {"name": p.home.name, "lat": p.home.latitude, "lon": p.home.longitude},
        "destinations": [destination(d) for d in p.destinations],
        "threats": [threat(t) for t in p.threats],
        "failed_nodes": list(p.failed_nodes),
    }


def storage(s: StorageSummary) -> dict[str, Any]:
    return {
        "generated_at": iso(s.generated_at),
        "volumes": [
            {
                "name": v.name,
                "node": v.node,
                "mountpoint": v.mountpoint,
                "size_bytes": _num(v.size_bytes, 0),
                "available_bytes": _num(v.available_bytes, 0),
                "used_percent": _num(v.used_percent),
            }
            for v in s.volumes
        ],
        "backup": {
            "state": s.backup.state(s.generated_at).value,
            "last_success_at": iso(s.backup.last_success_at),
        },
        "drive_configured": s.drive_configured,
        "failed_sources": list(s.failed_sources),
    }


def task(t: Task, today: date, subtasks: tuple[int, int] | None = None) -> dict[str, Any]:
    state = due_state(t, today)
    done, total = subtasks or (0, 0)
    return {
        "id": t.id,
        "title": t.title,
        "notes": t.notes,
        "column": t.column.value,
        "priority": t.priority.value,
        "project": t.project,
        "project_id": t.project_id,
        "parent_id": t.parent_id,
        "subtasks": {"done": done, "total": total},
        "due_date": t.due_date.isoformat() if t.due_date else None,
        "due_state": state.value if state else None,
        "created_at": iso(t.created_at),
        "updated_at": iso(t.updated_at),
        "completed_at": iso(t.completed_at),
    }


def board(b: TaskBoard) -> dict[str, Any]:
    return {
        "today": b.today.isoformat(),
        "wip_limit": b.wip_limit,
        "overdue": b.overdue,
        "projects": [{"name": p.name, "open": p.open_tasks, "overdue": p.overdue} for p in b.projects],
        "tasks": [task(t, b.today, b.subtasks.get(t.id)) for t in b.tasks],
    }


def task_with_subtasks(t: Task, children: list[Task], today: date) -> dict[str, Any]:
    done = sum(1 for c in children if c.column.value == "done")
    return task(t, today, (done, len(children))) | {"items": [task(c, today) for c in children]}


# ---------------------------------------------------------------- Workspace
def project(p: Project) -> dict[str, Any]:
    return {
        "id": p.id,
        "name": p.name,
        "description": p.description,
        "objectives": p.objectives,
        "context": p.context,
        "status": p.status.value,
        "status_label": PROJECT_STATUS_LABEL[p.status],
        "repo_url": p.repo_url,
        "created_at": iso(p.created_at),
        "updated_at": iso(p.updated_at),
    }


def progress(pr: Progress) -> dict[str, Any]:
    return {
        "percent": pr.percent,
        "tasks_total": pr.tasks_total,
        "tasks_done": pr.tasks_done,
        "tasks_doing": pr.tasks_doing,
        "tasks_overdue": pr.tasks_overdue,
        "subtasks_total": pr.subtasks_total,
        "subtasks_done": pr.subtasks_done,
        "milestones_total": pr.milestones_total,
        "milestones_done": pr.milestones_done,
        "open_issues": pr.open_issues,
        "entries_total": pr.entries_total,
        "last_activity_at": iso(pr.last_activity_at),
    }


def project_view(v: ProjectView) -> dict[str, Any]:
    return project(v.project) | {"progress": progress(v.progress)}


def entry(e: Entry) -> dict[str, Any]:
    return {
        "id": e.id,
        "project_id": e.project_id,
        "kind": e.kind.value,
        "kind_label": ENTRY_KIND_LABEL[e.kind],
        "title": e.title,
        "body": e.body,
        "status": e.status.value,
        "status_label": entry_status_label(e.kind, e.status),
        "url": e.url,
        "happens_on": e.happens_on.isoformat() if e.happens_on else None,
        "parent_id": e.parent_id,
        "author": e.author,
        "created_at": iso(e.created_at),
        "updated_at": iso(e.updated_at),
    }


def activity(a: Activity) -> dict[str, Any]:
    return {
        "id": a.id,
        "at": iso(a.at),
        "actor": a.actor,
        "action": a.action,
        "action_label": activity_label(a.action),
        "detail": a.detail,
    }


def entry_kinds() -> list[dict[str, Any]]:
    """Catálogo de tipos e dos nomes das situações de cada um (o painel não repete essas regras)."""
    return [
        {
            "kind": k.value,
            "label": ENTRY_KIND_LABEL[k],
            "statuses": {s.value: entry_status_label(k, s) for s in EntryStatus},
        }
        for k in EntryKind
    ]


def project_detail(d: ProjectDetail) -> dict[str, Any]:
    return project(d.project) | {
        "today": d.today.isoformat(),
        "progress": progress(d.progress),
        "tasks": [task_with_subtasks(t, list(d.subtasks.get(t.id, ())), d.today) for t in d.tasks],
        "entry_counts": {k.value: n for k, n in d.entry_counts.items()},
        "activity": [activity(a) for a in d.activity],
    }


def briefing(b: ProjectBriefing) -> dict[str, Any]:
    def tasks(items: tuple[Task, ...]) -> list[dict[str, Any]]:
        return [task(t, b.today, b.subtasks.get(t.id)) for t in items]

    return {
        "project": project(b.project),
        "today": b.today.isoformat(),
        "progress": progress(b.progress),
        "doing": tasks(b.doing),
        "next": tasks(b.next_up),
        "overdue": tasks(b.overdue),
        "open_issues": [entry(e) for e in b.open_issues],
        "decisions": [entry(e) for e in b.decisions],
        "lab": [entry(e) for e in b.lab],
        "milestones": [entry(e) for e in b.milestones],
        "activity": [activity(a) for a in b.activity],
    }


def history(h: NodeHistory, label: str) -> dict[str, Any]:
    digits = {"cpu": 1, "memory": 1, "temperature": 1, "rx": 0, "tx": 0}
    return {
        "node": h.node,
        "label": label,
        "hours": h.hours,
        "step_seconds": h.step_seconds,
        # [segundos desde 1970, valor]: compacto para o Pi Display desenhar
        "series": {
            name: [[int(t.timestamp()), round(v, digits.get(name, 1))] for t, v in points]
            for name, points in h.series.items()
        },
    }


def services(statuses: list[ServiceStatus], enabled: bool) -> dict[str, Any]:
    return {
        "enabled": enabled,
        "services": [
            {
                "key": st.service.key,
                "label": st.service.label,
                "description": st.service.description,
                "unit": st.service.unit,
                "state": st.state.value,
                "sub_state": st.sub_state,
                "since": iso(st.since),
                "restarts": st.restarts,
                "healthy": st.healthy,
                "claude_can_restart": st.service.allow_token,
            }
            for st in statuses
        ],
    }


def internet(r: InternetReport) -> dict[str, Any]:
    d = r.diagnosis
    u = r.uptime
    return {
        "verdict": d.verdict.value,
        "level": d.verdict.level.value,
        "title": d.title,
        "detail": d.detail,
        "latency_ms": _num(d.latency_ms),
        "loss_pct": _num(d.loss_pct, 0),
        "probes": [
            {
                "probe": p.probe,
                "name": p.name,
                "kind": p.kind.value,
                "method": p.method.value,
                "method_label": p.method.label,
                "target": p.target,
                "up": p.up,
                "latency_ms": _num(p.latency_ms),
                "loss_pct": _num(p.loss_pct, 0),
            }
            for p in r.probes
        ],
        "hours": r.hours,
        "uptime": {
            "availability_pct": None if u.availability_pct is None else round(u.availability_pct, 2),
            "down_minutes": u.down_minutes,
            "outage_count": u.outage_count,
            "outages": [{"start": iso(o.start), "end": iso(o.end), "minutes": o.minutes} for o in u.outages],
        },
        "latency": [[int(t.timestamp()), round(v, 1)] for t, v in r.latency],
        "measured_at": iso(r.measured_at),
    }


# ------------------------------------------------------------------ agentes
def resumo_agentes(r: Resumo) -> dict[str, Any]:
    return {"ativos": r.ativos, "esperando": r.esperando, "mais_antiga_em": iso(r.mais_antiga_em)}


def agente(v: AgenteVisto) -> dict[str, Any]:
    a = v.agente
    return {
        "nome": a.nome,
        "estado": v.estado.value,
        "pendentes": v.pendentes,
        "worktree": a.worktree,
        "branch": a.branch,
        "modo_permissao": a.modo_permissao,
        "ultima_acao": a.ultima_acao,
        "plano": [{"texto": p.texto, "estado": p.estado.value, "origem": p.origem.value} for p in a.plano],
        "iniciado_em": iso(a.iniciado_em),
        "atualizado_em": iso(a.atualizado_em),
    }


def painel_agentes(p: Painel) -> dict[str, Any]:
    return {
        "modo": p.modo.value,
        "agentes": [agente(v) for v in p.agentes],
        "resumo": resumo_agentes(p.resumo),
    }


def decisao(d: Decisao) -> dict[str, Any]:
    return {
        "id": d.id,
        "agente": d.agente,
        "tipo": d.tipo.value,
        "ferramenta": d.ferramenta,
        "resumo": d.resumo,
        "detalhe": d.detalhe,
        "risco": d.risco.value,
        "opcoes": list(d.opcoes),
        "status": d.status.value,
        "criada_em": iso(d.criada_em),
        "resolvida_em": iso(d.resolvida_em),
        "resolvida_por": d.resolvida_por,
        "resposta": d.resposta,
    }


def mensagem(m: Mensagem) -> dict[str, Any]:
    return {
        "id": m.id,
        "agente": m.agente,
        "texto": m.texto,
        "autor": m.autor,
        "criada_em": iso(m.criada_em),
        "entregue_em": iso(m.entregue_em),
    }


def atividade(a: Atividade) -> dict[str, Any]:
    return {"id": a.id, "agente": a.agente, "em": iso(a.em), "tipo": a.tipo.value, "texto": a.texto}
