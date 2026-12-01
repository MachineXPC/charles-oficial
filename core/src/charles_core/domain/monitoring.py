"""Saúde dos nós: as regras que decidem se o status geral fica verde, âmbar ou vermelho."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class HealthLevel(StrEnum):
    OK = "ok"
    UNKNOWN = "unknown"
    WARNING = "warning"
    CRITICAL = "critical"

    @property
    def rank(self) -> int:
        return _RANK[self]


_RANK = {HealthLevel.OK: 0, HealthLevel.UNKNOWN: 1, HealthLevel.WARNING: 2, HealthLevel.CRITICAL: 3}


@dataclass(frozen=True, slots=True)
class Health:
    level: HealthLevel
    reasons: tuple[str, ...] = ()

    @staticmethod
    def ok() -> Health:
        return Health(HealthLevel.OK)


def worst(healths: Iterable[Health]) -> Health:
    """Combina vários estados: o nível final é o pior; os motivos são somados em ordem de gravidade."""
    items = list(healths)
    if not items:
        return Health(HealthLevel.UNKNOWN, ("Sem dados",))
    level = max((h.level for h in items), key=lambda lv: lv.rank)
    ordered = sorted(items, key=lambda h: h.level.rank, reverse=True)
    reasons: list[str] = []
    for h in ordered:
        if h.level is HealthLevel.OK:
            continue
        for reason in h.reasons:
            if reason not in reasons:
                reasons.append(reason)
    return Health(level, tuple(reasons))


@dataclass(frozen=True, slots=True)
class Thresholds:
    temp_warning: float = 70.0
    temp_critical: float = 80.0
    memory_warning: float = 85.0
    memory_critical: float = 95.0
    disk_warning: float = 85.0
    disk_critical: float = 95.0
    cpu_warning: float = 90.0


@dataclass(frozen=True, slots=True)
class NodeInfo:
    name: str
    label: str
    role: str


@dataclass(frozen=True, slots=True)
class NodeMetrics:
    """Valores None significam 'métrica indisponível' — nunca é tratado como zero."""

    online: bool | None = None
    cpu_percent: float | None = None
    memory_percent: float | None = None
    memory_total_bytes: float | None = None
    temperature_celsius: float | None = None
    disk_percent: float | None = None
    uptime_seconds: float | None = None
    load1: float | None = None
    net_rx_bytes_per_second: float | None = None
    net_tx_bytes_per_second: float | None = None
    under_voltage_now: bool | None = None
    under_voltage_since_boot: bool | None = None
    throttled_now: bool | None = None
    upgrades_pending: int | None = None
    reboot_required: bool | None = None


@dataclass(frozen=True, slots=True)
class NodeStatus:
    info: NodeInfo
    metrics: NodeMetrics
    health: Health


def evaluate_node(info: NodeInfo, m: NodeMetrics, t: Thresholds) -> Health:
    label = info.label
    if m.online is None:
        return Health(HealthLevel.UNKNOWN, (f"{label}: sem dados de monitoramento",))
    if not m.online:
        return Health(HealthLevel.CRITICAL, (f"{label}: fora do ar",))

    checks: list[Health] = []

    def check(value: float | None, warn: float, crit: float, what: str, unit: str) -> None:
        if value is None:
            return
        if value >= crit:
            checks.append(Health(HealthLevel.CRITICAL, (f"{label}: {what} em {value:.0f}{unit}",)))
        elif value >= warn:
            checks.append(Health(HealthLevel.WARNING, (f"{label}: {what} em {value:.0f}{unit}",)))

    check(m.temperature_celsius, t.temp_warning, t.temp_critical, "temperatura", "°C")
    check(m.memory_percent, t.memory_warning, t.memory_critical, "memória", "%")
    check(m.disk_percent, t.disk_warning, t.disk_critical, "disco", "%")
    if m.cpu_percent is not None and m.cpu_percent >= t.cpu_warning:
        checks.append(Health(HealthLevel.WARNING, (f"{label}: CPU em {m.cpu_percent:.0f}%",)))

    if m.under_voltage_now:
        checks.append(Health(HealthLevel.CRITICAL, (f"{label}: alimentação insuficiente (subtensão)",)))
    elif m.under_voltage_since_boot:
        checks.append(Health(HealthLevel.WARNING, (f"{label}: houve subtensão desde o boot",)))
    if m.throttled_now:
        checks.append(Health(HealthLevel.WARNING, (f"{label}: CPU limitada (throttling)",)))

    return worst(checks) if checks else Health.ok()


class AlertSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"

    @property
    def rank(self) -> int:
        """Ordem de exibição: crítico primeiro (o valor em texto não serve: 'info' < 'warning')."""
        return {AlertSeverity.CRITICAL: 0, AlertSeverity.WARNING: 1, AlertSeverity.INFO: 2}[self]

    @classmethod
    def parse(cls, raw: str | None) -> AlertSeverity:
        try:
            return cls((raw or "").lower())
        except ValueError:
            return cls.WARNING


@dataclass(frozen=True, slots=True)
class Alert:
    name: str
    severity: AlertSeverity
    summary: str
    node: str | None = None
    active_since: datetime | None = None
    key: str = ""  # identidade estável (todos os rótulos); vazio = nome + nó


def alerts_health(alerts: Iterable[Alert], offline_nodes: frozenset[str] = frozenset()) -> Health:
    """Alertas viram motivos do status geral. Alertas de um nó que já aparece como fora do ar
    não repetem o problema (o motivo "fora do ar" já está lá)."""
    healths = []
    for a in alerts:
        if a.node is not None and a.node in offline_nodes:
            continue
        if a.severity is AlertSeverity.CRITICAL:
            healths.append(Health(HealthLevel.CRITICAL, (a.summary,)))
        elif a.severity is AlertSeverity.WARNING:
            healths.append(Health(HealthLevel.WARNING, (a.summary,)))
    return worst(healths) if healths else Health.ok()


@dataclass(frozen=True, slots=True)
class AssistantStatus:
    running: bool | None
    since: datetime | None = None

    def health(self) -> Health:
        if self.running is None:
            return Health(HealthLevel.UNKNOWN, ("Claude: status desconhecido",))
        if not self.running:
            return Health(HealthLevel.WARNING, ("Claude: sessão não está rodando",))
        return Health.ok()


@dataclass(frozen=True, slots=True)
class SourceStatus:
    name: str
    ok: bool
    detail: str = ""


@dataclass(frozen=True, slots=True)
class Overview:
    generated_at: datetime
    health: Health
    nodes: tuple[NodeStatus, ...]
    alerts: tuple[Alert, ...]
    assistant: AssistantStatus
    sources: tuple[SourceStatus, ...] = field(default_factory=tuple)


HISTORY_WINDOWS_HOURS = (6, 24, 168)
HISTORY_SERIES = ("cpu", "memory", "temperature", "rx", "tx")

Point = tuple[datetime, float]


@dataclass(frozen=True, slots=True)
class NodeHistory:
    """Séries de um nó numa janela de tempo (CPU %, RAM %, temperatura °C, rede bytes/s)."""

    node: str
    hours: int
    step_seconds: int
    series: dict[str, tuple[Point, ...]]


def history_step(hours: int, points: int = 180) -> int:
    """Passo entre pontos: ~180 pontos por gráfico, nunca menos de 1 min."""
    return max(60, hours * 3600 // points)
