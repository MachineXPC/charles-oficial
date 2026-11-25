"""Monitor de internet: diagnóstico, contagem de quedas, adaptador do Prometheus e rota da API."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from core_helpers import ORIGIN, FakeClock, login

from charles_core.application.cache import AsyncTTLCache
from charles_core.application.internet import InternetMonitor
from charles_core.domain.errors import UpstreamUnavailableError, ValidationFailedError
from charles_core.domain.internet import (
    InternetSeries,
    ProbeKind,
    ProbeMethod,
    ProbeReading,
    Verdict,
    diagnose,
    summarize_uptime,
)
from charles_core.infrastructure.prometheus import PrometheusClient, PrometheusConnectivitySource

LAN, NET = ProbeKind.LAN, ProbeKind.INTERNET
ICMP, DNS, HTTP = ProbeMethod.ICMP, ProbeMethod.DNS, ProbeMethod.HTTP


def reading(probe: str, kind: ProbeKind, method: ProbeMethod, up: bool = True, **kw: Any) -> ProbeReading:
    return ProbeReading(probe, kw.pop("name", probe), kind, method, "x", up, **kw)


def healthy(**overrides: dict[str, Any]) -> list[ProbeReading]:
    base = {
        "router": reading("router", LAN, ICMP, latency_ms=1.0, loss_pct=0.0),
        "cloudflare": reading("cloudflare", NET, ICMP, latency_ms=14.0, loss_pct=0.0),
        "google": reading("google", NET, ICMP, latency_ms=20.0, loss_pct=0.0),
        "https": reading("https", NET, HTTP, latency_ms=80.0),
        "dns-router": reading("dns-router", LAN, DNS, name="DNS do roteador"),
        "dns-cf": reading("dns-cf", NET, DNS, name="DNS Cloudflare"),
    }
    for key, changes in overrides.items():
        old = base[key]
        base[key] = ProbeReading(**{**{f: getattr(old, f) for f in old.__slots__}, **changes})
    return list(base.values())


# ------------------------------------------------------------------ diagnóstico
def test_all_good_reports_median_latency() -> None:
    d = diagnose(healthy())
    assert d.verdict is Verdict.OK and d.latency_ms == 17.0 and "17 ms" in d.detail


@pytest.mark.parametrize(
    ("overrides", "verdict", "words"),
    [
        # roteador fora: problema em casa — mesmo com o resto também fora
        (
            {"router": {"up": False}, "cloudflare": {"up": False}, "google": {"up": False}, "https": {"up": False}},
            Verdict.LAN_DOWN,
            "roteador",
        ),
        # roteador ok, nada lá fora: operadora
        ({"cloudflare": {"up": False}, "google": {"up": False}, "https": {"up": False}}, Verdict.OFFLINE, "operadora"),
        # tudo responde menos o DNS
        ({"dns-router": {"up": False}, "dns-cf": {"up": False}}, Verdict.DNS, "nomes"),
        ({"dns-router": {"up": False}}, Verdict.DNS, "1.1.1.1"),
        ({"google": {"loss_pct": 12.0}}, Verdict.UNSTABLE, "12%"),
        ({"cloudflare": {"latency_ms": 210.0}, "google": {"latency_ms": 190.0}}, Verdict.SLOW, "200 ms"),
        # um teste isolado falhando não é alarme
        ({"https": {"up": False}}, Verdict.OK, "só https"),
    ],
)
def test_diagnosis_separates_causes(overrides: dict[str, Any], verdict: Verdict, words: str) -> None:
    d = diagnose(healthy(**overrides))
    assert d.verdict is verdict, d
    assert words in (d.title + " " + d.detail)


def test_failed_ping_latency_is_ignored() -> None:
    # o blackbox reporta 0 ms quando o ping falha: não pode puxar a mediana para baixo
    d = diagnose(healthy(google={"up": False, "latency_ms": 0.0}))
    assert d.latency_ms == 14.0


def test_no_outside_probes_is_unknown() -> None:
    assert diagnose([reading("router", LAN, ICMP)]).verdict is Verdict.UNKNOWN
    assert Verdict.UNKNOWN.level.value == "unknown" and Verdict.OFFLINE.level.value == "critical"


# ------------------------------------------------------------------ quedas
T0 = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)


def series(values: str, step: int = 60) -> list[tuple[datetime, float]]:
    """'1 1 0 0 _ 1': cada caractere é um ponto; '_' = buraco (sem medição)."""
    out = []
    for i, ch in enumerate(values.split()):
        if ch != "_":
            out.append((T0 + timedelta(seconds=i * step), float(ch)))
    return out


def test_uptime_counts_outages_and_minutes() -> None:
    u = summarize_uptime(series("1 1 0 0 0 1 1 0 1 1"), 60)
    assert u.outage_count == 2 and u.down_minutes == 4
    assert u.availability_pct == pytest.approx(60.0)
    latest, first = u.outages
    assert (latest.minutes, latest.start, latest.end) == (1, T0 + timedelta(minutes=7), T0 + timedelta(minutes=8))
    assert (first.minutes, first.start) == (3, T0 + timedelta(minutes=2))


def test_uptime_gap_is_not_an_outage_and_open_outage_stays_open() -> None:
    gap = summarize_uptime(series("1 1 _ _ _ 1 1"), 60)
    assert gap.outage_count == 0 and gap.availability_pct == 100.0  # ninguém medindo ≠ internet caiu
    still_down = summarize_uptime(series("1 1 1 0 0"), 60)
    assert still_down.outages[0].end is None and still_down.down_minutes == 2
    assert summarize_uptime([], 60).availability_pct is None


def test_uptime_weekly_blocks_of_5_minutes() -> None:
    u = summarize_uptime(series("1 0 1 1", step=300), 300)
    assert u.down_minutes == 5 and u.outages[0].minutes == 5


# ------------------------------------------------------------------ adaptador
def _vector(*items: tuple[dict[str, str], float]) -> httpx.Response:
    result = [{"metric": m, "value": [1_700_000_000, str(v)]} for m, v in items]
    return httpx.Response(200, json={"status": "success", "data": {"resultType": "vector", "result": result}})


async def test_prometheus_readings_parsing() -> None:
    lab = {"job": "probe-icmp", "kind": "lan", "probe": "router", "target_name": "Roteador", "instance": "192.168.1.1"}
    net = {"job": "probe-icmp", "kind": "internet", "probe": "google", "target_name": "Google", "instance": "8.8.8.8"}
    dns = {"job": "probe-dns", "kind": "internet", "probe": "dns-cf", "instance": "1.1.1.1"}
    dns["target_name"] = "DNS\x1b[31m CF"  # caractere de controle (ANSI) num rótulo
    bad_kind = {**net, "probe": "x", "kind": "marte"}
    bad_id = {**net, "probe": 'a"} or vector(1)'}

    old_router = {**lab, "instance": "192.168.0.1"}  # alvo antigo, ainda "vivo" após reiniciar o Prometheus

    def ids(labels: dict[str, str]) -> dict[str, str]:
        return {"probe": labels["probe"], "instance": labels["instance"]}

    def handler(request: httpx.Request) -> httpx.Response:
        q = request.url.params["query"]
        if q.startswith("probe_success"):
            return _vector((old_router, 0), (lab, 1), (net, 0), (dns, 1), (bad_kind, 1), (bad_id, 1))
        if q.startswith("timestamp("):
            return _vector((ids(old_router), 1_699_999_000), (ids(lab), 1_700_000_000), (ids(net), 1_700_000_000))
        if "icmp_duration" in q:
            return _vector((ids(lab), 0.9), (ids(net), 0.0), (ids(old_router), 0.0))
        if "probe_duration_seconds" in q:
            return _vector((ids(dns), 21.0))
        return _vector((ids(lab), 0.0), (ids(net), 100.0), (ids(old_router), 100.0))  # perda

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        readings = await PrometheusConnectivitySource(PrometheusClient(http, "http://prom")).probe_readings()
    by = {r.probe: r for r in readings}
    assert [r.probe for r in readings] == ["router", "google", "dns-cf"]  # inválidos fora; LAN primeiro
    assert by["router"].up and by["router"].target == "192.168.1.1"  # a série mais recente vence a antiga
    assert by["router"].latency_ms == 0.9 and by["router"].loss_pct == 0.0
    assert by["google"].up is False and by["google"].latency_ms is None and by["google"].loss_pct == 100.0
    assert by["dns-cf"].method is ProbeMethod.DNS and by["dns-cf"].latency_ms == 21.0
    assert "\x1b" not in by["dns-cf"].name  # caracteres de controle removidos


async def test_prometheus_series_queries() -> None:
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.params["query"], request.url.params["step"]))
        values = [[1_700_000_000, "1"], [1_700_000_060, "0"]]
        return httpx.Response(
            200,
            json={"status": "success", "data": {"resultType": "matrix", "result": [{"metric": {}, "values": values}]}},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        s = await PrometheusConnectivitySource(PrometheusClient(http, "http://prom")).internet_series(24)
    assert s.up_step_seconds == 60 and [v for _, v in s.up] == [1.0, 0.0]
    (up_q, up_step), (lat_q, lat_step) = seen
    assert up_q.startswith("min_over_time(") and "[60s:30s]" in up_q and up_step == "60"
    assert "> 0" in lat_q and lat_step == "480"


# ------------------------------------------------------------------ aplicação
class BrokenSource:
    calls = 0

    async def probe_readings(self) -> list[ProbeReading]:
        BrokenSource.calls += 1
        raise UpstreamUnavailableError("prometheus", "sem conexão")

    async def internet_series(self, hours: int) -> InternetSeries:
        raise UpstreamUnavailableError("prometheus", "sem conexão")


async def test_monitor_survives_prometheus_down(clock: FakeClock) -> None:
    monitor = InternetMonitor(BrokenSource(), clock, AsyncTTLCache())
    report = await monitor.report()
    assert report.diagnosis.verdict is Verdict.UNKNOWN and "Prometheus" in report.diagnosis.detail
    assert report.uptime.availability_pct is None and report.probes == ()
    await monitor.report()
    assert BrokenSource.calls == 1  # a falha também fica em cache: não martela o Prometheus
    with pytest.raises(ValidationFailedError):
        await monitor.report(hours=3)


def test_internet_api(client: Any) -> None:
    login(client)
    data = client.get("/api/v1/internet").json()
    assert data["verdict"] == "ok" and data["level"] == "ok" and data["hours"] == 24
    assert {p["probe"] for p in data["probes"]} >= {"router", "cloudflare", "dns-router"}
    assert data["uptime"]["outage_count"] == 2 and data["uptime"]["down_minutes"] == 8  # quedas simuladas de hoje
    assert 170 <= len(data["latency"]) <= 190
    week = client.get("/api/v1/internet", params={"hours": 168}).json()
    assert week["uptime"]["outage_count"] == 4
    assert client.get("/api/v1/internet", params={"hours": 6}).status_code == 422

    client.post("/api/v1/auth/lock", headers={"Origin": ORIGIN})
    assert client.get("/api/v1/internet").status_code == 200  # visível no modo vitrine (é status)


def test_internet_requires_login(client: Any) -> None:
    assert client.get("/api/v1/internet").status_code == 401
