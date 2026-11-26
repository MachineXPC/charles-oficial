"""Cliente dos agentes dos nós. Cada requisição é assinada com HMAC-SHA256 + carimbo de
tempo + nonce: a chave nunca trafega na rede e uma requisição capturada não pode ser
reenviada (replay).

A resposta também é conferida: o agente a assina com a mesma chave, presa ao nonce desta
requisição, ao método, ao caminho, ao status, a um carimbo de tempo e ao SHA-256 do corpo.
Resposta sem assinatura, com assinatura errada, antiga ou de outra requisição é recusada.
Protocolo completo em docs/SECURITY.md ("Protocolo Core ↔ agente")."""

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
MAX_RESPONSE_SKEW_SECONDS = 30
RESPONSE_SIGNATURE_VERSION = "charles-resp-v1"
MAX_CONNECTIONS = 2000
MAX_BANS = 500
SNAPSHOT_PATH = "/v1/snapshot"


def sign(key: bytes, method: str, path: str, timestamp: int, nonce: str) -> str:
    message = f"{method.upper()}\n{path}\n{timestamp}\n{nonce}".encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def sign_response(key: bytes, method: str, path: str, nonce: str, status: int, timestamp: int, body: bytes) -> str:
    """Assinatura da resposta do agente: igual à de agent/charles_agent.py."""
    digest = hashlib.sha256(body).hexdigest()
    message = f"{RESPONSE_SIGNATURE_VERSION}\n{method.upper()}\n{path}\n{nonce}\n{status}\n{timestamp}\n{digest}"
    return hmac.new(key, message.encode(), hashlib.sha256).hexdigest()


def verify_response(
    key: bytes,
    method: str,
    path: str,
    nonce: str,
    status: int,
    headers: Any,
    body: bytes,
    now: float,
) -> str | None:
    """None se a resposta é autêntica; senão, o motivo (sem dados sensíveis)."""
    raw_ts = headers.get("X-Charles-Response-Timestamp", "")
    signature = headers.get("X-Charles-Response-Signature", "")
    if not raw_ts or not signature:
        return "resposta sem assinatura (agente desatualizado? atualize o agente do nó)"
    try:
        timestamp = int(raw_ts)
    except ValueError:
        return "carimbo de tempo da resposta inválido"
    if abs(now - timestamp) > MAX_RESPONSE_SKEW_SECONDS:
        return "resposta antiga ou relógio fora de sincronia"
    expected = sign_response(key, method, path, nonce, status, timestamp, body)
    if not hmac.compare_digest(expected, signature):
        return "assinatura da resposta inválida (resposta adulterada ou chave diferente)"
    return None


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
    def __init__(
        self,
        client: httpx.AsyncClient,
        endpoints: Sequence[AgentEndpoint],
        clock: Callable[[], float] = time.time,
        unavailable: dict[str, str] | None = None,
    ) -> None:
        self._client = client
        self._endpoints = {e.node: e for e in endpoints}
        self._now = clock
        # Nós configurados cuja chave ainda não foi instalada: aparecem como inacessíveis, com o motivo.
        self._unavailable = dict(unavailable or {})

    def nodes(self) -> Sequence[str]:
        return [*self._endpoints, *(n for n in self._unavailable if n not in self._endpoints)]

    async def snapshot(self, node: str) -> AgentSnapshot:
        if node in self._unavailable:
            raise UpstreamUnavailableError(f"agente:{node}", self._unavailable[node])
        endpoint = self._endpoints[node]
        source = f"agente:{node}"
        url = endpoint.base_url.rstrip("/") + SNAPSHOT_PATH
        headers = signed_headers(endpoint.key, "GET", SNAPSHOT_PATH, now=self._now)
        nonce = headers["X-Charles-Nonce"]
        try:
            async with self._client.stream("GET", url, headers=headers) as resp:
                if resp.status_code != 200:
                    raise UpstreamUnavailableError(source, f"HTTP {resp.status_code}")
                status = resp.status_code
                resp_headers = resp.headers
                chunks: list[bytes] = []
                size = 0
                async for chunk in resp.aiter_bytes():
                    size += len(chunk)
                    if size > MAX_RESPONSE_BYTES:
                        raise UpstreamUnavailableError(source, "resposta grande demais")
                    chunks.append(chunk)
        except httpx.HTTPError as exc:
            raise UpstreamUnavailableError(source, f"sem conexão ({type(exc).__name__})") from exc
        raw = b"".join(chunks)
        problem = verify_response(endpoint.key, "GET", SNAPSHOT_PATH, nonce, status, resp_headers, raw, self._now())
        if problem is not None:
            raise UpstreamUnavailableError(source, problem)
        try:
            body = json.loads(raw)
        except ValueError as exc:
            raise UpstreamUnavailableError(source, "JSON inválido") from exc
        return parse_snapshot(node, body)
