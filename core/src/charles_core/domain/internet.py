"""Monitor de internet: o que os testes do servidor (que roda o blackbox) dizem, traduzido num diagnóstico em português.

A ideia central é SEPARAR as causas, porque cada uma tem uma ação diferente:
  - o roteador não responde       → problema dentro de casa (roteador, cabo, energia);
  - o roteador responde, nada fora → problema na operadora;
  - a internet responde, DNS não  → os sites "não abrem", mas a conexão existe (trocar o DNS resolve).
"""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from .monitoring import HealthLevel, Point

SLOW_LATENCY_MS = 150.0  # acima disso, chamadas de vídeo e jogos já sofrem
UNSTABLE_LOSS_PCT = 5.0  # perda de pacotes nos últimos 10 min
OUTAGES_SHOWN = 20  # o painel desenha todas na linha do tempo e lista as mais recentes


class ProbeKind(StrEnum):
    LAN = "lan"  # dentro de casa (roteador)
    INTERNET = "internet"  # fora de casa


class ProbeMethod(StrEnum):
    ICMP = "icmp"  # ping
    DNS = "dns"  # resolução de nomes
    HTTP = "http"  # página HTTPS de teste (204)

    @property
    def label(self) -> str:
        return {"icmp": "ping", "dns": "DNS", "http": "HTTPS"}[self.value]


@dataclass(frozen=True, slots=True)
class ProbeReading:
    """Último resultado de um teste."""

    probe: str  # identificador curto (router, cloudflare, dns-router…)
    name: str  # nome para pessoas ("Roteador")
    kind: ProbeKind
    method: ProbeMethod
    target: str
    up: bool
    latency_ms: float | None = None
    loss_pct: float | None = None  # só ping: perda nos últimos 10 min


class Verdict(StrEnum):
    OK = "ok"
    SLOW = "slow"
    UNSTABLE = "unstable"
    DNS = "dns"
    OFFLINE = "offline"
    LAN_DOWN = "lan_down"
    UNKNOWN = "unknown"

    @property
    def level(self) -> HealthLevel:
        return _LEVEL[self]


_LEVEL = {
    Verdict.OK: HealthLevel.OK,
    Verdict.SLOW: HealthLevel.WARNING,
    Verdict.UNSTABLE: HealthLevel.WARNING,
    Verdict.DNS: HealthLevel.WARNING,
    Verdict.OFFLINE: HealthLevel.CRITICAL,
    Verdict.LAN_DOWN: HealthLevel.CRITICAL,
    Verdict.UNKNOWN: HealthLevel.UNKNOWN,
}


@dataclass(frozen=True, slots=True)
class Diagnosis:
    verdict: Verdict
    title: str
    detail: str
    latency_ms: float | None = None
    loss_pct: float | None = None


def _fmt_ms(value: float) -> str:
    return f"{value:.1f} ms" if value < 10 else f"{value:.0f} ms"


def diagnose(readings: Sequence[ProbeReading]) -> Diagnosis:
    """Regras em ordem de gravidade: a primeira que bate é o diagnóstico."""
    router = [r for r in readings if r.kind is ProbeKind.LAN and r.method is ProbeMethod.ICMP]
    outside = [r for r in readings if r.kind is ProbeKind.INTERNET and r.method is not ProbeMethod.DNS]
    dns = [r for r in readings if r.method is ProbeMethod.DNS]

    pings = [r for r in outside if r.method is ProbeMethod.ICMP]
    rtts = [r.latency_ms for r in pings if r.up and r.latency_ms is not None and r.latency_ms > 0]
    latency = statistics.median(rtts) if rtts else None
    losses = [r.loss_pct for r in pings if r.loss_pct is not None]
    loss = max(losses) if losses else None

    def result(verdict: Verdict, title: str, detail: str) -> Diagnosis:
        return Diagnosis(verdict, title, detail, latency, loss)

    if not outside:
        return result(Verdict.UNKNOWN, "Sem medições", "O monitor de internet ainda não mediu nada.")
    if router and not any(r.up for r in router):
        return result(
            Verdict.LAN_DOWN,
            "Rede de casa fora",
            "O servidor não alcança o roteador: veja se o roteador está ligado e o cabo de rede do servidor.",
        )
    if not any(r.up for r in outside):
        return result(
            Verdict.OFFLINE,
            "Sem internet",
            "O roteador responde, mas nada lá fora: o problema é na operadora. Reiniciar o modem costuma ajudar.",
        )
    failing_dns = [r for r in dns if not r.up]
    if dns and len(failing_dns) == len(dns):
        return result(Verdict.DNS, "Internet sem DNS", "Há conexão, mas os nomes dos sites não resolvem.")
    if failing_dns:
        names = ", ".join(r.name for r in failing_dns)
        return result(
            Verdict.DNS, f"{names} falhando", "Os outros servidores DNS respondem: use 1.1.1.1 no roteador por ora."
        )
    if loss is not None and loss >= UNSTABLE_LOSS_PCT:
        return result(Verdict.UNSTABLE, "Internet instável", f"{loss:.0f}% dos pings se perderam nos últimos 10 min.")
    if latency is not None and latency > SLOW_LATENCY_MS:
        return result(Verdict.SLOW, "Internet lenta", f"Latência de {_fmt_ms(latency)} (o normal é abaixo de 60 ms).")
    failing = [r for r in outside if not r.up]
    if failing:
        names = ", ".join(r.name for r in failing)
        return result(Verdict.OK, "Internet OK", f"Funcionando; só {names} não respondeu no último teste.")
    detail = f"Latência de {_fmt_ms(latency)}, sem perda de pacotes." if latency is not None else "Tudo respondendo."
    return result(Verdict.OK, "Internet OK", detail)


@dataclass(frozen=True, slots=True)
class Outage:
    start: datetime
    end: datetime | None  # None = ainda fora do ar
    minutes: int


@dataclass(frozen=True, slots=True)
class UptimeSummary:
    availability_pct: float | None  # None = sem dados na janela
    down_minutes: int
    outages: tuple[Outage, ...]  # as mais recentes primeiro
    outage_count: int


def summarize_uptime(points: Sequence[Point], step_seconds: int) -> UptimeSummary:
    """Recebe a série "internet no ar?" (1/0) a cada `step_seconds` e conta quedas e minutos fora.

    Buracos na série (Prometheus ou blackbox parados) contam como "sem dados", não como queda:
    não dá para afirmar que a internet caiu se ninguém estava medindo."""
    if not points:
        return UptimeSummary(None, 0, (), 0)
    gap = timedelta(seconds=step_seconds * 1.5)
    step_minutes = step_seconds / 60
    outages: list[Outage] = []
    current_start: datetime | None = None
    current_points = 0
    previous: datetime | None = None
    down = 0

    def close(end: datetime | None) -> None:
        nonlocal current_start, current_points
        if current_start is not None:
            outages.append(Outage(current_start, end, max(1, round(current_points * step_minutes))))
        current_start, current_points = None, 0

    for stamp, value in points:
        if previous is not None and stamp - previous > gap:
            close(previous)  # buraco: encerra a queda no último ponto medido
        if value < 0.5:
            down += 1
            if current_start is None:
                current_start = stamp
            current_points += 1
        else:
            close(stamp)
        previous = stamp
    close(None)  # se terminou fora do ar, a queda continua aberta

    availability = 100.0 * (len(points) - down) / len(points)
    recent = tuple(reversed(outages))[:OUTAGES_SHOWN]
    return UptimeSummary(availability, round(down * step_minutes), recent, len(outages))


@dataclass(frozen=True, slots=True)
class InternetReport:
    """O que o painel e o Claude recebem: diagnóstico agora + histórico da janela."""

    diagnosis: Diagnosis
    probes: tuple[ProbeReading, ...]
    hours: int
    uptime: UptimeSummary
    latency: tuple[Point, ...]  # mediana do ping lá fora, para o mini-gráfico
    measured_at: datetime


INTERNET_WINDOWS_HOURS = (24, 168)  # hoje e a semana


@dataclass(frozen=True, slots=True)
class InternetSeries:
    """Séries brutas da janela: "internet no ar?" (1/0) e latência média (ms)."""

    up: tuple[Point, ...]
    up_step_seconds: int
    latency: tuple[Point, ...]


def uptime_step(hours: int) -> int:
    """1 min para o dia; 5 min para a semana (cada ponto = "caiu em algum momento nesse bloco?")."""
    return 60 if hours <= 24 else 300
