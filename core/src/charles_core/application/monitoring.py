from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence

from ..domain.errors import NotFoundError, UpstreamUnavailableError, ValidationFailedError
from ..domain.monitoring import (
    HISTORY_WINDOWS_HOURS,
    Alert,
    AssistantStatus,
    Health,
    HealthLevel,
    NodeHistory,
    NodeInfo,
    NodeMetrics,
    NodeStatus,
    Overview,
    SourceStatus,
    Thresholds,
    alerts_health,
    evaluate_node,
    worst,
)
from ..domain.network import SondaSnapshot
from ..domain.services import ServiceState
from .cache import AsyncTTLCache
from .ports import Clock, MetricsSource, SondaGateway
from .services import ServiceControl

log = logging.getLogger(__name__)


def _describe(exc: BaseException) -> str:
    if isinstance(exc, UpstreamUnavailableError):
        return exc.detail
    return type(exc).__name__


class SondaSnapshots:
    """Busca os 'retratos' das sondas de todos os nós em paralelo, com cache curto.
    Compartilhado entre monitoramento (status do Claude) e rede (globo)."""

    def __init__(self, gateway: SondaGateway, cache: AsyncTTLCache, ttl: float = 5.0) -> None:
        self._gateway = gateway
        self._cache = cache
        self._ttl = ttl

    def nodes(self) -> Sequence[str]:
        return self._gateway.nodes()

    async def all(self) -> dict[str, SondaSnapshot | BaseException]:
        return await self._cache.get_or_load("sondas:all", self._load, self._ttl)

    async def _load(self) -> dict[str, SondaSnapshot | BaseException]:
        names = list(self._gateway.nodes())
        results = await asyncio.gather(*(self._gateway.snapshot(n) for n in names), return_exceptions=True)
        out: dict[str, SondaSnapshot | BaseException] = {}
        for name, result in zip(names, results, strict=True):
            if isinstance(result, BaseException):
                log.warning("sonda do nó %s indisponível: %s", name, _describe(result), extra={"node": name})
            out[name] = result
        return out


class MonitoringService:
    def __init__(
        self,
        nodes: Sequence[NodeInfo],
        metrics: MetricsSource,
        snapshots: SondaSnapshots,
        assistant_node: str | None,
        thresholds: Thresholds,
        clock: Clock,
        cache: AsyncTTLCache,
        ttl: float = 5.0,
        services: ServiceControl | None = None,
    ) -> None:
        self._services = services
        self._nodes = tuple(nodes)
        self._metrics = metrics
        self._snapshots = snapshots
        self._assistant_node = assistant_node
        self._thresholds = thresholds
        self._clock = clock
        self._cache = cache
        self._ttl = ttl

    async def overview(self) -> Overview:
        return await self._cache.get_or_load("overview", self._load, self._ttl)

    async def _services_health(self) -> list[Health]:
        """Terminal ou sonda parados viram motivo no status geral. (A sessão do Claude já é coberta pelo
        status do assistente, e o Core obviamente está de pé se está respondendo.)"""
        if self._services is None:
            return []
        out = []
        for status in await self._services.statuses():
            key = status.service.key
            if key in ("claude", "core") or status.healthy or status.state is ServiceState.UNKNOWN:
                continue
            level = HealthLevel.CRITICAL if status.state is ServiceState.FAILED else HealthLevel.WARNING
            out.append(Health(level, (f"{status.service.label}: {status.state.value}",)))
        return out

    def node(self, name: str) -> NodeInfo:
        for info in self._nodes:
            if info.name == name:
                return info
        raise NotFoundError(f"Nó '{name}' não existe.")

    async def history(self, name: str, hours: int) -> NodeHistory:
        """Histórico de um nó configurado (o nome é validado antes de chegar ao Prometheus)."""
        if hours not in HISTORY_WINDOWS_HOURS:
            raise ValidationFailedError("Janela inválida: use 6, 24 ou 168 horas.")
        info = self.node(name)
        return await self._cache.get_or_load(
            f"history:{info.name}:{hours}", lambda: self._metrics.node_history(info.name, hours), 60.0
        )

    async def _load(self) -> Overview:
        metrics_r, alerts_r, snaps = await asyncio.gather(
            self._metrics.node_metrics(self._nodes),
            self._metrics.active_alerts(),
            self._snapshots.all(),
            return_exceptions=True,
        )
        sources: list[SourceStatus] = []

        metrics: dict[str, NodeMetrics] = {}
        if isinstance(metrics_r, BaseException):
            log.warning("prometheus indisponível: %s", _describe(metrics_r))
            sources.append(SourceStatus("prometheus", False, _describe(metrics_r)))
        else:
            metrics = metrics_r
            sources.append(SourceStatus("prometheus", True))

        alerts: list[Alert] = []
        if isinstance(alerts_r, BaseException):
            sources.append(SourceStatus("alertas", False, _describe(alerts_r)))
        else:
            alerts = alerts_r

        assistant = AssistantStatus(running=None)
        if self._assistant_node and not isinstance(snaps, BaseException):
            snap = snaps.get(self._assistant_node)
            if isinstance(snap, SondaSnapshot) and snap.assistant is not None:
                assistant = snap.assistant
            elif isinstance(snap, BaseException):
                sources.append(SourceStatus(f"sonda:{self._assistant_node}", False, _describe(snap)))

        statuses = []
        for info in self._nodes:
            m = metrics.get(info.name, NodeMetrics())
            statuses.append(NodeStatus(info=info, metrics=m, health=evaluate_node(info, m, self._thresholds)))

        parts: list[Health] = [s.health for s in statuses]
        offline = frozenset(s.info.name for s in statuses if s.metrics.online is False)
        parts.append(alerts_health(alerts, offline))
        parts.append(assistant.health())
        parts.extend(await self._services_health())
        overall = worst(parts)

        return Overview(
            generated_at=self._clock.now(),
            health=overall,
            nodes=tuple(statuses),
            alerts=tuple(sorted(alerts, key=lambda a: (a.severity.rank, a.name, a.node or ""))),
            assistant=assistant,
            sources=tuple(sources),
        )
