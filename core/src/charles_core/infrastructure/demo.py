"""Adaptadores de DEMONSTRAÇÃO: dados sintéticos para ver o painel sem o hardware real.
Nunca são usados com demo.enabled = false."""

from __future__ import annotations

import math
import random
import time
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from ..application.ports import VolumeSpec
from ..domain.internet import InternetSeries, ProbeKind, ProbeMethod, ProbeReading, uptime_step
from ..domain.monitoring import (
    HISTORY_SERIES,
    Alert,
    AlertSeverity,
    AssistantStatus,
    NodeHistory,
    NodeInfo,
    NodeMetrics,
    history_step,
)
from ..domain.network import Ban, Connection, Direction, GeoLocation, SondaSnapshot
from ..domain.services import CATALOG, ServiceState, ServiceStatus
from ..domain.storage import BackupStatus, Volume

_BOOT = time.time() - 3 * 86400 - 5 * 3600

# A demo mostra a topologia de hoje: a máquina principal (T110 II, x86), o Pi Display e a sentinela
# (o antigo Pi Backend). Os perfis "backend" e "storage" valem para quem montar a de 3 aparelhos.
_PROFILE = {
    "principal": {"cpu": 24, "mem": 52, "temp": 51, "disk": 38, "mem_total": 8.0e9},
    "display": {"cpu": 46, "mem": 69, "temp": 63, "disk": 52, "mem_total": 0.91e9},
    "sentinela": {"cpu": 3, "mem": 24, "temp": 47, "disk": 29, "mem_total": 0.91e9},
    "backend": {"cpu": 28, "mem": 74, "temp": 58, "disk": 41, "mem_total": 0.91e9},
    "storage": {"cpu": 9, "mem": 38, "temp": 44, "disk": 23, "mem_total": 7.7e9},
}
_X86 = ("principal", "storage")  # sem as métricas de subtensão/limitação do Raspberry Pi


def _wave(base: float, amplitude: float, period: float, phase: float = 0.0) -> float:
    t = time.time()
    return base + amplitude * math.sin(2 * math.pi * t / period + phase) + random.uniform(-1.5, 1.5)


class DemoMetricsSource:
    async def node_metrics(self, nodes: Sequence[NodeInfo]) -> dict[str, NodeMetrics]:
        out = {}
        for i, info in enumerate(nodes):
            p = _PROFILE.get(info.name, _PROFILE["principal"])
            pi = info.role not in _X86
            out[info.name] = NodeMetrics(
                online=True,
                cpu_percent=max(1.0, _wave(p["cpu"], p["cpu"] * 0.4, 47, i)),
                memory_percent=_wave(p["mem"], 3, 120, i),
                memory_total_bytes=p["mem_total"],
                temperature_celsius=_wave(p["temp"], 3, 90, i),
                disk_percent=p["disk"],
                uptime_seconds=time.time() - _BOOT + i * 3600,
                load1=max(0.05, _wave(p["cpu"] / 30, 0.3, 60, i)),
                net_rx_bytes_per_second=max(0.0, _wave(180_000 if not pi else 40_000, 30_000, 20, i)),
                net_tx_bytes_per_second=max(0.0, _wave(60_000, 20_000, 25, i)),
                under_voltage_now=False if pi else None,
                under_voltage_since_boot=(info.name == "display") if pi else None,
                throttled_now=False if pi else None,
                upgrades_pending=0 if pi else 3,
                reboot_required=False,
            )
        return out

    async def active_alerts(self) -> list[Alert]:
        return [
            Alert(
                name="UpdatesPending",
                severity=AlertSeverity.INFO,
                summary="principal: 3 atualizações aguardando instalação",
                node="principal",
                active_since=datetime.now(UTC) - timedelta(hours=7),
            )
        ]

    async def volumes(self, specs: Sequence[VolumeSpec]) -> list[Volume]:
        # (nó, ponto de montagem) → (tamanho, fração livre): SSD de 240 GB e HDD de 4 TB da máquina
        # principal; o cartão SD de 16 GB da sentinela.
        sizes = {
            ("principal", "/"): (60e9, 0.62),
            ("principal", "/srv/data"): (160e9, 0.88),
            ("principal", "/srv/backup"): (4e12, 0.93),
            ("sentinela", "/"): (16e9, 0.74),
        }
        out = []
        for s in specs:
            size, free = sizes.get((s.node, s.mountpoint), (100e9, 0.5))
            out.append(Volume(s.name, s.node, s.mountpoint, size, size * free))
        return out

    async def backup_status(self) -> BackupStatus:
        return BackupStatus(last_success_at=datetime.now(UTC) - timedelta(hours=5, minutes=12), last_run_ok=True)

    async def node_history(self, node: str, hours: int) -> NodeHistory:
        p = _PROFILE.get(node, _PROFILE["principal"])
        step = history_step(hours)
        end = datetime.now(UTC)
        count = hours * 3600 // step
        rng = random.Random(f"{node}-{hours}")  # mesma curva a cada consulta (não "pisca")
        series: dict[str, list[tuple[datetime, float]]] = {k: [] for k in HISTORY_SERIES}
        for i in range(count + 1):
            t = end - timedelta(seconds=(count - i) * step)
            day = math.sin(2 * math.pi * (t.hour + t.minute / 60 - 9) / 24)  # mais carga durante o dia
            spike = 25 if rng.random() < 0.02 else 0
            series["cpu"].append((t, max(1.0, p["cpu"] * (1 + 0.45 * day) + rng.uniform(-4, 4) + spike)))
            series["memory"].append((t, min(99.0, p["mem"] + 4 * day + rng.uniform(-1.5, 1.5))))
            series["temperature"].append((t, p["temp"] + 5 * day + rng.uniform(-1, 1) + spike / 6))
            series["rx"].append((t, max(0.0, 60_000 * (1.3 + day) + rng.uniform(0, 40_000))))
            series["tx"].append((t, max(0.0, 25_000 * (1.2 + day) + rng.uniform(0, 15_000))))
        return NodeHistory(node, hours, step, {k: tuple(v) for k, v in series.items()})


# (probe, nome, tipo, método, alvo, latência típica em ms)
_DEMO_PROBES = (
    ("router", "Roteador", ProbeKind.LAN, ProbeMethod.ICMP, "192.168.1.1", 1.2),
    ("cloudflare", "Cloudflare", ProbeKind.INTERNET, ProbeMethod.ICMP, "1.1.1.1", 14.0),
    ("google", "Google", ProbeKind.INTERNET, ProbeMethod.ICMP, "8.8.8.8", 19.0),
    ("https-google", "HTTPS Google", ProbeKind.INTERNET, ProbeMethod.HTTP, "https://www.google.com/generate_204", 88.0),
    (
        "https-cloudflare",
        "HTTPS Cloudflare",
        ProbeKind.INTERNET,
        ProbeMethod.HTTP,
        "https://cp.cloudflare.com/generate_204",
        71.0,
    ),
    ("dns-router", "DNS do roteador", ProbeKind.LAN, ProbeMethod.DNS, "192.168.1.1", 9.0),
    ("dns-cloudflare", "DNS Cloudflare", ProbeKind.INTERNET, ProbeMethod.DNS, "1.1.1.1", 17.0),
)
# Quedas simuladas: (horas atrás, minutos fora). Uma de hoje, outras na semana.
_DEMO_OUTAGES = ((3.6, 6), (15.2, 2), (40.0, 18), (97.5, 4))


class DemoConnectivitySource:
    async def probe_readings(self) -> list[ProbeReading]:
        rng = random.Random()
        return [
            ProbeReading(
                probe,
                name,
                kind,
                method,
                target,
                True,
                round(ms * rng.uniform(0.85, 1.3), 1),
                0.0 if method is ProbeMethod.ICMP else None,
            )
            for probe, name, kind, method, target, ms in _DEMO_PROBES
        ]

    async def internet_series(self, hours: int) -> InternetSeries:
        step = uptime_step(hours)
        end = datetime.now(UTC).replace(second=0, microsecond=0)
        count = hours * 3600 // step
        down = [(end - timedelta(hours=h), timedelta(minutes=m)) for h, m in _DEMO_OUTAGES if h < hours]
        up: list[tuple[datetime, float]] = []
        for i in range(count + 1):
            t = end - timedelta(seconds=(count - i) * step)
            block = timedelta(seconds=step)  # como o min_over_time real: caiu em algum momento do bloco?
            is_down = any(start < t + block and start + length > t for start, length in down)
            up.append((t, 0.0 if is_down else 1.0))
        lat_step = history_step(hours)
        rng = random.Random(f"internet-{hours}")
        latency: list[tuple[datetime, float]] = []
        for i in range(hours * 3600 // lat_step + 1):
            t = end - timedelta(seconds=(hours * 3600 // lat_step - i) * lat_step)
            evening = max(0.0, math.sin(2 * math.pi * (t.hour - 14) / 24))  # rede mais cheia à noite
            latency.append((t, 15 + 14 * evening + rng.uniform(-2, 3) + (40 if rng.random() < 0.01 else 0)))
        return InternetSeries(tuple(up), step, tuple(latency))


# IPs públicos reais de serviços conhecidos, com localização aproximada — só para ilustrar.
_DESTINATIONS = {
    "160.79.104.10": GeoLocation(37.77, -122.42, "US", "Estados Unidos", "San Francisco", "Anthropic"),
    "140.82.112.3": GeoLocation(37.78, -122.39, "US", "Estados Unidos", "San Francisco", "GitHub"),
    "151.101.2.132": GeoLocation(40.71, -74.0, "US", "Estados Unidos", "Nova York", "Fastly (Debian)"),
    "46.235.231.111": GeoLocation(51.51, -0.13, "GB", "Reino Unido", "Londres", "Mythic Beasts (Raspberry Pi)"),
    "54.236.113.205": GeoLocation(39.04, -77.49, "US", "Estados Unidos", "Ashburn", "Amazon (Docker Hub)"),
    "200.160.7.186": GeoLocation(-23.55, -46.63, "BR", "Brasil", "São Paulo", "NIC.br (NTP)"),
    "1.1.1.1": GeoLocation(-23.5, -46.6, "BR", "Brasil", "São Paulo", "Cloudflare (DNS)"),
    "185.199.108.133": GeoLocation(50.11, 8.68, "DE", "Alemanha", "Frankfurt", "Fastly (GitHub)"),
    "149.154.167.220": GeoLocation(52.37, 4.9, "NL", "Holanda", "Amsterdã", "Telegram"),
}
_THREATS = {
    "45.155.205.233": GeoLocation(52.37, 4.9, "NL", "Holanda", "Amsterdã", "Scanner (exemplo)"),
}


_LAYOUT = {
    "principal": [
        "160.79.104.10", "160.79.104.10", "140.82.112.3", "151.101.2.132", "200.160.7.186",
        "54.236.113.205", "185.199.108.133", "1.1.1.1",
    ],
    "display": ["46.235.231.111", "200.160.7.186", "1.1.1.1"],
    "sentinela": ["149.154.167.220", "1.1.1.1"],
}  # fmt: skip
_LAN = {"principal": "192.168.1.10", "display": "192.168.1.11", "sentinela": "192.168.1.12"}
_ALWAYS_ON = "160.79.104.10"  # Anthropic


class DemoSondaGateway:
    def nodes(self) -> Sequence[str]:
        return list(_LAYOUT)

    async def snapshot(self, node: str) -> SondaSnapshot:
        now = datetime.now(UTC)
        # Destinos vêm e vão (15% de chance de sumir a cada leitura), exceto a Anthropic:
        # a sessão do Claude fica sempre aberta. (Também deixa os testes determinísticos.)
        conns = [
            Connection(node, ip, 443, random.randint(40000, 60000), Direction.OUTBOUND)
            for ip in _LAYOUT[node]
            if ip == _ALWAYS_ON or random.random() > 0.15
        ]
        if node == "principal":
            conns.append(Connection(node, _LAN["display"], 50433, 443, Direction.INBOUND))
            conns.append(Connection(node, _LAN["sentinela"], 51012, 9101, Direction.OUTBOUND))
            conns.append(Connection(node, _LAN["sentinela"], 51013, 9100, Direction.OUTBOUND))
        if node == "sentinela":
            conns.append(Connection(node, _LAN["principal"], 48211, 443, Direction.OUTBOUND))  # o /healthz
        bans: list[Ban] = []
        if node == "principal":
            bans = [
                Ban(node, "192.168.1.73", "sshd", now - timedelta(hours=2, minutes=8)),
                Ban(node, "45.155.205.233", "sshd", now - timedelta(minutes=41)),
            ]
        assistant = None
        if node == "principal":
            assistant = AssistantStatus(running=True, since=now - timedelta(hours=3, minutes=20))
        return SondaSnapshot(
            node=node, collected_at=now, connections=tuple(conns), bans=tuple(bans), assistant=assistant
        )


class DemoGeoLocator:
    def locate(self, ip: str) -> GeoLocation | None:
        return _DESTINATIONS.get(ip) or _THREATS.get(ip)


class DemoServiceManager:
    """Serviços de mentira: o reinício passa por "activating" por 3 s, como no systemd real."""

    def __init__(self) -> None:
        now = datetime.now(UTC)
        self._since = {s.unit: now - timedelta(hours=3, minutes=20 + i) for i, s in enumerate(CATALOG)}
        self._busy_until: dict[str, datetime] = {}

    async def status(self, units: Sequence[str]) -> dict[str, ServiceStatus]:
        now = datetime.now(UTC)
        out = {}
        for service in CATALOG:
            if service.unit not in units:
                continue
            busy = self._busy_until.get(service.unit)
            state = ServiceState.ACTIVATING if busy and busy > now else ServiceState.ACTIVE
            out[service.unit] = ServiceStatus(service, state, "running", self._since[service.unit], 0)
        return out

    async def restart(self, unit: str) -> None:
        now = datetime.now(UTC)
        self._busy_until[unit] = now + timedelta(seconds=3)
        self._since[unit] = now + timedelta(seconds=3)
