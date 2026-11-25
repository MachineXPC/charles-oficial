"""Cliente dos agentes dos nós. Cada requisição é assinada com HMAC-SHA256 + carimbo de
tempo + nonce: a chave nunca trafega na rede e uma requisição capturada não pode ser
reenviada (replay)."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

from ..domain.errors import UpstreamUnavailableError
from ..domain.monitoring import AssistantStatus
from ..domain.network import AgentSnapshot, Ban, Connection, Direction, normalize_ip

MAX_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_CONNECTIONS = 2000
MAX_BANS = 500
SNAPSHOT_PATH = "/v1/snapshot"


def sign(key: bytes, method: str, path: str, timestamp: int, nonce: str) -> str:
    message = f"{method.upper()}\n{path}\n{timestamp}\n{nonce}".encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def signed_headers(key: bytes, method: str, path: str, now: Callable[[], float] = time.time) -> dict[str, str]:
    timestamp = int(now())
    nonce = secrets.token_hex(16)
    return {
        "X-Charles-Timestamp": str(timestamp),
        "X-Charles-Nonce": nonce,
        "X-Charles-Signature": sign(key, method, path, timestamp, nonce),
    }


@dataclass(frozen=True, slots=True)
class AgentEndpoint:
    node: str
    base_url: str
    key: bytes


def _port(raw: Any) -> int | None:
    return raw if isinstance(raw, int) and 0 <= raw <= 65535 else None


def _ts(raw: Any) -> datetime | None:
    if isinstance(raw, int | float) and 0 < raw < 1e11:
        return datetime.fromtimestamp(raw, UTC)
    return None


def parse_snapshot(node: str, body: Any) -> AgentSnapshot:
    """Valida tudo que vem do agente: um nó comprometido não deve conseguir derrubar o Core."""
    if not isinstance(body, dict) or body.get("version") != 1:
        raise UpstreamUnavailableError(f"agente:{node}", "versão de protocolo desconhecida")
    if body.get("node") != node:
        raise UpstreamUnavailableError(f"agente:{node}", "agente respondeu com outro nome de nó")

    connections: list[Connection] = []
    for item in (body.get("connections") or [])[:MAX_CONNECTIONS]:
        if not isinstance(item, dict):
            continue
        ip = normalize_ip(str(item.get("remote_ip", "")))
        rport, lport = _port(item.get("remote_port")), _port(item.get("local_port"))
        direction = item.get("direction")
        if ip is None or rport is None or lport is None or direction not in ("inbound", "outbound"):
            continue
        connections.append(Connection(node, ip, rport, lport, Direction(direction)))

    bans: list[Ban] = []
    for item in (body.get("bans") or [])[:MAX_BANS]:
        if not isinstance(item, dict):
            continue
        ip = normalize_ip(str(item.get("ip", "")))
        when = _ts(item.get("banned_at"))
        jail = str(item.get("jail", ""))[:40]
        if ip is None or when is None:
            continue
        bans.append(Ban(node=node, ip=ip, jail=jail or "?", banned_at=when))

    assistant = None
    raw_assistant = body.get("assistant")
    if isinstance(raw_assistant, dict) and isinstance(raw_assistant.get("running"), bool):
        assistant = AssistantStatus(running=raw_assistant["running"], since=_ts(raw_assistant.get("since")))

    return AgentSnapshot(
        node=node,
        collected_at=_ts(body.get("collected_at")) or datetime.now(UTC),
        connections=tuple(connections),
        bans=tuple(bans),
        assistant=assistant,
    )


class HttpAgentGateway:
    def __init__(self, client: httpx.AsyncClient, endpoints: Sequence[AgentEndpoint]) -> None:
        self._client = client
        self._endpoints = {e.node: e for e in endpoints}

    def nodes(self) -> Sequence[str]:
        return list(self._endpoints)

    async def snapshot(self, node: str) -> AgentSnapshot:
        endpoint = self._endpoints[node]
        source = f"agente:{node}"
        url = endpoint.base_url.rstrip("/") + SNAPSHOT_PATH
        headers = signed_headers(endpoint.key, "GET", SNAPSHOT_PATH)
        try:
            async with self._client.stream("GET", url, headers=headers) as resp:
                if resp.status_code != 200:
                    raise UpstreamUnavailableError(source, f"HTTP {resp.status_code}")
                chunks: list[bytes] = []
                size = 0
                async for chunk in resp.aiter_bytes():
                    size += len(chunk)
                    if size > MAX_RESPONSE_BYTES:
                        raise UpstreamUnavailableError(source, "resposta grande demais")
                    chunks.append(chunk)
        except httpx.HTTPError as exc:
            raise UpstreamUnavailableError(source, f"sem conexão ({type(exc).__name__})") from exc
        try:
            body = json.loads(b"".join(chunks))
        except ValueError as exc:
            raise UpstreamUnavailableError(source, "JSON inválido") from exc
        return parse_snapshot(node, body)
