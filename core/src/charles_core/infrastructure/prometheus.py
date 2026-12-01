"""Leitura de métricas e alertas do Prometheus (que roda na máquina principal, ou no nó de storage)."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import re
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from ..application.ports import VolumeSpec
from ..domain.errors import UpstreamUnavailableError
from ..domain.internet import InternetSeries, ProbeKind, ProbeMethod, ProbeReading, uptime_step
from ..domain.monitoring import Alert, AlertSeverity, NodeHistory, NodeInfo, NodeMetrics, Point, history_step
from ..domain.storage import BackupStatus, Volume

log = logging.getLogger(__name__)

_NODE_RE = re.compile(r"^[a-z][a-z0-9-]{0,30}$")
_IGNORED_NICS = 'device!~"lo|docker.*|veth.*|br-.*|virbr.*"'
_REAL_FS = 'fstype!~"tmpfs|overlay|squashfs|devtmpfs|ramfs"'

NODE_QUERIES: dict[str, str] = {
    "up": 'max by (node) (up{job="node"})',
    "cpu": '100 * (1 - avg by (node) (rate(node_cpu_seconds_total{mode="idle"}[2m])))',
    "mem": "100 * (1 - max by (node) (node_memory_MemAvailable_bytes) / max by (node) (node_memory_MemTotal_bytes))",
    "mem_total": "max by (node) (node_memory_MemTotal_bytes)",
    "temp": "max by (node) (node_thermal_zone_temp) or max by (node) (node_hwmon_temp_celsius)",
    "disk": f'100 * (1 - max by (node) (node_filesystem_avail_bytes{{mountpoint="/",{_REAL_FS}}})'
    f' / max by (node) (node_filesystem_size_bytes{{mountpoint="/",{_REAL_FS}}}))',
    "uptime": "max by (node) (node_time_seconds - node_boot_time_seconds)",
    "load1": "max by (node) (node_load1)",
    "rx": f"sum by (node) (rate(node_network_receive_bytes_total{{{_IGNORED_NICS}}}[2m]))",
    "tx": f"sum by (node) (rate(node_network_transmit_bytes_total{{{_IGNORED_NICS}}}[2m]))",
    "uv_now": 'max by (node) (rpi_throttled{flag="under_voltage_now"})',
    "uv_boot": 'max by (node) (rpi_throttled{flag="under_voltage_occurred"})',
    "throttled": 'max by (node) (rpi_throttled{flag="throttled_now"})',
    "upgrades": "sum by (node) (apt_upgrades_pending)",
    "reboot": "max by (node) (node_reboot_required)",
}

Sample = tuple[dict[str, str], float]


def _finite(raw: Any) -> float | None:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


class PrometheusClient:
    def __init__(self, client: httpx.AsyncClient, base_url: str) -> None:
        self._client = client
        self._base = base_url.rstrip("/")

    async def _get(self, path: str, params: dict[str, str] | None = None) -> Any:
        try:
            resp = await self._client.get(f"{self._base}{path}", params=params)
        except httpx.HTTPError as exc:
            raise UpstreamUnavailableError("prometheus", f"sem conexão ({type(exc).__name__})") from exc
        if resp.status_code != 200:
            raise UpstreamUnavailableError("prometheus", f"HTTP {resp.status_code}")
        try:
            body = resp.json()
        except ValueError as exc:
            raise UpstreamUnavailableError("prometheus", "resposta inválida") from exc
        if not isinstance(body, dict) or body.get("status") != "success":
            raise UpstreamUnavailableError("prometheus", "consulta rejeitada")
        return body.get("data")

    async def query(self, promql: str) -> list[Sample]:
        data = await self._get("/api/v1/query", {"query": promql})
        if not isinstance(data, dict) or data.get("resultType") != "vector":
            raise UpstreamUnavailableError("prometheus", "formato inesperado")
        samples: list[Sample] = []
        for item in data.get("result", []):
            if not isinstance(item, dict):
                continue
            metric = item.get("metric") or {}
            value = item.get("value") or []
            number = _finite(value[1]) if isinstance(value, list) and len(value) == 2 else None
            if number is not None and isinstance(metric, dict):
                samples.append(({str(k): str(v) for k, v in metric.items()}, number))
        return samples

    async def query_range(self, promql: str, start: datetime, end: datetime, step: int) -> list[Point]:
        """Uma série (a primeira) de uma consulta por intervalo, como [(momento, valor), ...]."""
        data = await self._get(
            "/api/v1/query_range",
            {"query": promql, "start": f"{start.timestamp():.0f}", "end": f"{end.timestamp():.0f}", "step": str(step)},
        )
        if not isinstance(data, dict) or data.get("resultType") != "matrix":
            raise UpstreamUnavailableError("prometheus", "formato inesperado")
        result = data.get("result") or []
        if not result or not isinstance(result[0], dict):
            return []
        points: list[Point] = []
        for pair in result[0].get("values") or []:
            if not isinstance(pair, list) or len(pair) != 2:
                continue
            value = _finite(pair[1])
            stamp = _finite(pair[0])
            if value is not None and stamp is not None:
                points.append((datetime.fromtimestamp(stamp, UTC), value))
        return points

    async def alerts(self) -> list[dict[str, Any]]:
        data = await self._get("/api/v1/alerts")
        alerts = data.get("alerts", []) if isinstance(data, dict) else []
        return [a for a in alerts if isinstance(a, dict)]


def _by_node(samples: list[Sample]) -> dict[str, float]:
    return {labels["node"]: value for labels, value in samples if "node" in labels}


def _fingerprint(labels: dict[Any, Any]) -> str:
    """Mesmos rótulos = mesmo alerta (ex.: DNSFailing do roteador ≠ DNSFailing da Cloudflare)."""
    canonical = "\n".join(f"{k}={v}" for k, v in sorted((str(k), str(v)) for k, v in labels.items()))
    return hashlib.sha256(canonical.encode()).hexdigest()[:24]


def _parse_time(raw: Any) -> datetime | None:
    if not isinstance(raw, str):
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(UTC)
    except ValueError:
        return None


class PrometheusMetricsSource:
    def __init__(self, client: PrometheusClient) -> None:
        self._client = client

    async def node_metrics(self, nodes: Sequence[NodeInfo]) -> dict[str, NodeMetrics]:
        names = list(NODE_QUERIES)
        results = await asyncio.gather(*(self._client.query(NODE_QUERIES[n]) for n in names), return_exceptions=True)
        series: dict[str, dict[str, float]] = {}
        for name, result in zip(names, results, strict=True):
            if isinstance(result, BaseException):
                if name == "up":  # sem 'up' não dá para afirmar nada sobre os nós
                    raise result
                log.info("métrica %s indisponível", name)
                continue
            series[name] = _by_node(result)

        def val(metric: str, node: str) -> float | None:
            return series.get(metric, {}).get(node)

        def flag(metric: str, node: str) -> bool | None:
            v = val(metric, node)
            return None if v is None else v >= 1

        out: dict[str, NodeMetrics] = {}
        for info in nodes:
            n = info.name
            up = val("up", n)
            upgrades = val("upgrades", n)
            out[n] = NodeMetrics(
                online=None if up is None else up >= 1,
                cpu_percent=val("cpu", n),
                memory_percent=val("mem", n),
                memory_total_bytes=val("mem_total", n),
                temperature_celsius=val("temp", n),
                disk_percent=val("disk", n),
                uptime_seconds=val("uptime", n),
                load1=val("load1", n),
                net_rx_bytes_per_second=val("rx", n),
                net_tx_bytes_per_second=val("tx", n),
                under_voltage_now=flag("uv_now", n),
                under_voltage_since_boot=flag("uv_boot", n),
                throttled_now=flag("throttled", n),
                upgrades_pending=None if upgrades is None else int(upgrades),
                reboot_required=flag("reboot", n),
            )
        return out

    async def active_alerts(self) -> list[Alert]:
        raw = await self._client.alerts()
        alerts: list[Alert] = []
        for item in raw:
            if item.get("state") != "firing":
                continue
            labels = item.get("labels") or {}
            annotations = item.get("annotations") or {}
            if not isinstance(labels, dict) or not isinstance(annotations, dict):
                continue
            name = str(labels.get("alertname", "Alerta"))
            alerts.append(
                Alert(
                    name=name,
                    severity=AlertSeverity.parse(labels.get("severity")),
                    summary=str(annotations.get("summary") or name)[:300],
                    node=str(labels["node"]) if "node" in labels else None,
                    active_since=_parse_time(item.get("activeAt")),
                    key=_fingerprint(labels),
                )
            )
        return alerts

    async def volumes(self, specs: Sequence[VolumeSpec]) -> list[Volume]:
        if not specs:
            return []
        size_q = f"max by (node, mountpoint) (node_filesystem_size_bytes{{{_REAL_FS}}})"
        avail_q = f"max by (node, mountpoint) (node_filesystem_avail_bytes{{{_REAL_FS}}})"
        size, avail = await asyncio.gather(self._client.query(size_q), self._client.query(avail_q))
        sizes = {(lb.get("node"), lb.get("mountpoint")): v for lb, v in size}
        avails = {(lb.get("node"), lb.get("mountpoint")): v for lb, v in avail}
        return [
            Volume(
                name=s.name,
                node=s.node,
                mountpoint=s.mountpoint,
                size_bytes=sizes.get((s.node, s.mountpoint)),
                available_bytes=avails.get((s.node, s.mountpoint)),
            )
            for s in specs
        ]

    async def node_history(self, node: str, hours: int) -> NodeHistory:
        # O nome do nó já foi validado contra a configuração (regex [a-z][a-z0-9-]*): seguro na consulta.
        if not _NODE_RE.fullmatch(node):
            raise ValueError("nome de nó inválido")
        step = history_step(hours)
        window = f"[{max(300, step)}s]"
        sel = f'node="{node}"'
        queries = {
            "cpu": f'100 * (1 - avg(rate(node_cpu_seconds_total{{mode="idle",{sel}}}{window})))',
            "memory": f"100 * (1 - max(node_memory_MemAvailable_bytes{{{sel}}})"
            f" / max(node_memory_MemTotal_bytes{{{sel}}}))",
            "temperature": f"max(node_thermal_zone_temp{{{sel}}}) or max(node_hwmon_temp_celsius{{{sel}}})",
            "rx": f"sum(rate(node_network_receive_bytes_total{{{sel},{_IGNORED_NICS}}}{window}))",
            "tx": f"sum(rate(node_network_transmit_bytes_total{{{sel},{_IGNORED_NICS}}}{window}))",
        }
        end = datetime.now(UTC)
        start = end - timedelta(hours=hours)
        names = list(queries)
        results = await asyncio.gather(
            *(self._client.query_range(queries[n], start, end, step) for n in names), return_exceptions=True
        )
        series: dict[str, tuple[Point, ...]] = {}
        for name, result in zip(names, results, strict=True):
            if isinstance(result, BaseException):
                if isinstance(result, UpstreamUnavailableError) and name == "cpu":
                    raise result
                series[name] = ()
            else:
                series[name] = tuple(result)
        return NodeHistory(node=node, hours=hours, step_seconds=step, series=series)

    async def backup_status(self) -> BackupStatus:
        last, ok, partial = await asyncio.gather(
            self._client.query("max(charles_backup_last_success_timestamp_seconds)"),
            self._client.query("max(charles_backup_last_run_success)"),
            self._client.query("max(charles_backup_last_run_partial)"),
        )
        last_success = datetime.fromtimestamp(last[0][1], UTC) if last and last[0][1] > 0 else None
        last_ok = (ok[0][1] >= 1) if ok else None
        last_partial = (partial[0][1] >= 1) if partial else None  # None: script antigo, sem a métrica
        return BackupStatus(last_success_at=last_success, last_run_ok=last_ok, last_run_partial=last_partial)


# ---------------------------------------------------------------- monitor de internet
_PROBE_ID_RE = re.compile(r"^[a-z0-9-]{1,30}$")
_PROBE_JOBS = 'job=~"probe-(icmp|dns|http)"'
_OUTSIDE = 'kind="internet", job=~"probe-icmp|probe-http"'
_RTT_OUTSIDE = 'probe_icmp_duration_seconds{phase="rtt", kind="internet"}'


def _clean_text(raw: str, limit: int) -> str:
    text = "".join(ch for ch in raw if ch.isprintable()).strip()
    return text[:limit]


class PrometheusConnectivitySource:
    """Lê o que o blackbox_exporter mediu (jobs probe-* no prometheus.yml)."""

    def __init__(self, client: PrometheusClient) -> None:
        self._client = client

    async def probe_readings(self) -> list[ProbeReading]:
        success, stamps, rtt, duration, loss = await asyncio.gather(
            self._client.query(f"probe_success{{{_PROBE_JOBS}}}"),
            self._client.query(f"timestamp(probe_success{{{_PROBE_JOBS}}})"),
            self._client.query('1000 * probe_icmp_duration_seconds{phase="rtt", job="probe-icmp"}'),
            self._client.query('1000 * probe_duration_seconds{job=~"probe-(dns|http)"}'),
            self._client.query('100 * (1 - avg_over_time(probe_success{job="probe-icmp"}[10m]))'),
        )

        def key(labels: dict[str, str]) -> tuple[str, str]:
            return labels.get("probe", ""), labels.get("instance", "")

        latency = {key(labels): value for labels, value in (*rtt, *duration)}
        losses = {key(labels): value for labels, value in loss}
        seen_at = {key(labels): value for labels, value in stamps}
        # Depois de mudar um alvo (ex.: IP do roteador) e reiniciar o Prometheus, a série antiga
        # continua "viva" por até 5 min: o mesmo teste apareceria duas vezes. Fica a mais recente.
        newest: dict[str, tuple[float, dict[str, str], float]] = {}
        for labels, value in success:
            probe = labels.get("probe", "")
            stamp = seen_at.get(key(labels), 0.0)
            if probe not in newest or stamp > newest[probe][0]:
                newest[probe] = (stamp, labels, value)

        readings: list[ProbeReading] = []
        for probe, (_, labels, value) in newest.items():
            try:
                kind = ProbeKind(labels.get("kind", ""))
                method = ProbeMethod(labels.get("job", "").removeprefix("probe-"))
            except ValueError:
                continue
            if not _PROBE_ID_RE.fullmatch(probe):
                continue
            up = value >= 0.5
            k = key(labels)
            readings.append(
                ProbeReading(
                    probe=probe,
                    name=_clean_text(labels.get("target_name", probe), 40) or probe,
                    kind=kind,
                    method=method,
                    target=_clean_text(labels.get("instance", ""), 80),
                    up=up,
                    latency_ms=latency.get(k) if up else None,  # teste que falhou mede 0: não é latência
                    loss_pct=max(0.0, losses[k]) if k in losses else None,
                )
            )
        order = {ProbeMethod.ICMP: 0, ProbeMethod.HTTP: 1, ProbeMethod.DNS: 2}
        readings.sort(key=lambda r: (r.kind is not ProbeKind.LAN, order[r.method], r.name))
        return readings

    async def internet_series(self, hours: int) -> InternetSeries:
        step = uptime_step(hours)
        lat_step = history_step(hours)
        end = datetime.now(UTC)
        start = end - timedelta(hours=hours)
        # "caiu em algum momento deste bloco?": min_over_time sobre a subconsulta de 30 s em 30 s.
        up_query = f"min_over_time((max(probe_success{{{_OUTSIDE}}}))[{step}s:30s])"
        lat_query = f"1000 * avg(avg_over_time(({_RTT_OUTSIDE} > 0)[{lat_step}s:30s]))"
        up, latency = await asyncio.gather(
            self._client.query_range(up_query, start, end, step),
            self._client.query_range(lat_query, start, end, lat_step),
            return_exceptions=True,
        )
        if isinstance(up, BaseException):
            raise up
        return InternetSeries(
            up=tuple(up), up_step_seconds=step, latency=() if isinstance(latency, BaseException) else tuple(latency)
        )
