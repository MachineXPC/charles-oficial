"""Rede: conexões reais dos nós e ameaças bloqueadas, prontas para o globo."""

from __future__ import annotations

import ipaddress
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from .monitoring import AssistantStatus


class Direction(StrEnum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class IpScope(StrEnum):
    PUBLIC = "public"
    LAN = "lan"
    LOOPBACK = "loopback"
    OTHER = "other"


def ip_scope(raw: str) -> IpScope:
    try:
        ip = ipaddress.ip_address(raw)
    except ValueError:
        return IpScope.OTHER
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if ip.is_loopback:
        return IpScope.LOOPBACK
    if ip.is_global:
        return IpScope.PUBLIC
    if ip.is_private or ip.is_link_local:
        return IpScope.LAN
    return IpScope.OTHER


def normalize_ip(raw: str) -> str | None:
    """Valida e normaliza um IP vindo de fora (agente). Retorna None se inválido."""
    try:
        ip = ipaddress.ip_address(raw.strip())
    except (ValueError, AttributeError):
        return None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return str(ip.ipv4_mapped)
    return str(ip)


@dataclass(frozen=True, slots=True)
class Connection:
    node: str
    remote_ip: str
    remote_port: int
    local_port: int
    direction: Direction


@dataclass(frozen=True, slots=True)
class Ban:
    node: str
    ip: str
    jail: str
    banned_at: datetime


@dataclass(frozen=True, slots=True)
class AgentSnapshot:
    node: str
    collected_at: datetime
    connections: tuple[Connection, ...] = ()
    bans: tuple[Ban, ...] = ()
    assistant: AssistantStatus | None = None


@dataclass(frozen=True, slots=True)
class GeoLocation:
    latitude: float
    longitude: float
    country_code: str = ""
    country: str = ""
    city: str = ""
    organization: str = ""


@dataclass(frozen=True, slots=True)
class Destination:
    ip: str
    scope: IpScope
    location: GeoLocation | None
    nodes: tuple[str, ...]
    ports: tuple[int, ...]
    connections: int
    inbound: bool


@dataclass(frozen=True, slots=True)
class Threat:
    ip: str
    scope: IpScope
    location: GeoLocation | None
    jail: str
    node: str
    banned_at: datetime


@dataclass(frozen=True, slots=True)
class HomeLocation:
    name: str
    latitude: float
    longitude: float


@dataclass(frozen=True, slots=True)
class NetworkPicture:
    generated_at: datetime
    home: HomeLocation
    destinations: tuple[Destination, ...]
    threats: tuple[Threat, ...]
    failed_nodes: tuple[str, ...] = field(default_factory=tuple)


Locator = Callable[[str], GeoLocation | None]


@dataclass(slots=True)
class _Bucket:
    scope: IpScope
    nodes: set[str] = field(default_factory=set)
    ports: set[int] = field(default_factory=set)
    count: int = 0
    inbound: bool = False


def aggregate_destinations(connections: Iterable[Connection], locate: Locator, limit: int = 150) -> list[Destination]:
    """Agrupa conexões por IP remoto (ignorando loopback) e ordena pelas mais usadas."""
    buckets: dict[str, _Bucket] = {}
    for c in connections:
        scope = ip_scope(c.remote_ip)
        if scope in (IpScope.LOOPBACK, IpScope.OTHER):
            continue
        b = buckets.setdefault(c.remote_ip, _Bucket(scope))
        b.nodes.add(c.node)
        b.ports.add(c.local_port if c.direction is Direction.INBOUND else c.remote_port)
        b.count += 1
        b.inbound = b.inbound or c.direction is Direction.INBOUND

    ranked = sorted(buckets.items(), key=lambda kv: (-kv[1].count, kv[0]))[:limit]
    return [
        Destination(
            ip=ip,
            scope=b.scope,
            location=locate(ip) if b.scope is IpScope.PUBLIC else None,
            nodes=tuple(sorted(b.nodes)),
            ports=tuple(sorted(b.ports))[:8],
            connections=b.count,
            inbound=b.inbound,
        )
        for ip, b in ranked
    ]


def build_threats(bans: Iterable[Ban], locate: Locator, limit: int = 50) -> list[Threat]:
    latest: dict[tuple[str, str], Ban] = {}
    for ban in bans:
        key = (ban.ip, ban.node)
        if key not in latest or ban.banned_at > latest[key].banned_at:
            latest[key] = ban
    ordered = sorted(latest.values(), key=lambda b: b.banned_at, reverse=True)[:limit]
    threats = []
    for ban in ordered:
        scope = ip_scope(ban.ip)
        threats.append(
            Threat(
                ip=ban.ip,
                scope=scope,
                location=locate(ban.ip) if scope is IpScope.PUBLIC else None,
                jail=ban.jail,
                node=ban.node,
                banned_at=ban.banned_at,
            )
        )
    return threats
