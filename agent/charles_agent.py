#!/usr/bin/env python3
"""Charles Agent — roda em cada nó e responde, somente leitura, três perguntas do Core:

1. Com quem este nó está conversando agora? (conexões TCP de /proc/net/tcp*)
2. Quem o fail2ban bloqueou? (arquivo gravado por uma ação do fail2ban)
3. A sessão do Claude está rodando? (procura o processo do usuário configurado)

Segurança:
- Só biblioteca padrão do Python: nenhuma dependência de terceiros para manter.
- Roda como usuário sem privilégios, com sandbox do systemd.
- Cada requisição precisa de assinatura HMAC-SHA256 com carimbo de tempo e nonce
  (a chave nunca trafega; requisições capturadas não podem ser reenviadas).
- Cada RESPOSTA a uma requisição autenticada também é assinada (mesma chave), presa ao nonce da
  requisição, ao status e ao SHA-256 do corpo: quem estiver no meio do caminho não consegue trocar
  os dados sem o Core perceber. Protocolo completo em docs/SECURITY.md.
- Opcionalmente aceita só IPs listados (além do firewall).
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import logging
import os
import pwd
import re
import sys
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

VERSION = 1
SNAPSHOT_PATH = "/v1/snapshot"
MAX_SKEW_SECONDS = 30
MAX_CONNECTIONS = 2000
MAX_BANS = 500
BAN_MAX_AGE_SECONDS = 7 * 86400
TCP_ESTABLISHED = "01"
TCP_LISTEN = "0A"
NONCE_RE = re.compile(r"^[0-9a-f]{32}$")
JAIL_RE = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
NODE_RE = re.compile(r"^[a-z][a-z0-9-]{0,30}$")

log = logging.getLogger("charles-agent")


# ---------------------------------------------------------------- /proc/net
def decode_address(raw: str) -> tuple[str, int]:
    """'0100007F:1F90' → ('127.0.0.1', 8080). O kernel grava cada palavra de 32 bits em little-endian."""
    hex_ip, hex_port = raw.split(":")
    data = bytes.fromhex(hex_ip)
    if len(data) == 4:
        ip: ipaddress.IPv4Address | ipaddress.IPv6Address = ipaddress.IPv4Address(data[::-1])
    elif len(data) == 16:
        ip = ipaddress.IPv6Address(b"".join(data[i : i + 4][::-1] for i in range(0, 16, 4)))
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
    else:
        raise ValueError("endereço com tamanho inesperado")
    return str(ip), int(hex_port, 16)


@dataclass(frozen=True)
class Socket:
    local_ip: str
    local_port: int
    remote_ip: str
    remote_port: int
    state: str


def parse_proc_net(text: str) -> list[Socket]:
    sockets: list[Socket] = []
    for line in text.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 4:
            continue
        try:
            local_ip, local_port = decode_address(parts[1])
            remote_ip, remote_port = decode_address(parts[2])
        except ValueError:
            continue
        sockets.append(Socket(local_ip, local_port, remote_ip, remote_port, parts[3].upper()))
    return sockets


def summarize_connections(sockets: list[Socket]) -> list[dict[str, Any]]:
    listening = {s.local_port for s in sockets if s.state == TCP_LISTEN}
    out: list[dict[str, Any]] = []
    for s in sockets:
        if s.state != TCP_ESTABLISHED or ipaddress.ip_address(s.remote_ip).is_loopback:
            continue
        inbound = s.local_port in listening
        out.append(
            {
                "remote_ip": s.remote_ip,
                "remote_port": s.remote_port,
                "local_port": s.local_port,
                "direction": "inbound" if inbound else "outbound",
            }
        )
        if len(out) >= MAX_CONNECTIONS:
            break
    return out


def read_connections(proc_root: Path) -> list[dict[str, Any]]:
    sockets: list[Socket] = []
    for name in ("tcp", "tcp6"):
        path = proc_root / "net" / name
        try:
            sockets.extend(parse_proc_net(path.read_text(encoding="ascii", errors="replace")))
        except OSError:
            continue
    return summarize_connections(sockets)


# ---------------------------------------------------------------- fail2ban
def parse_bans(text: str, now: float) -> list[dict[str, Any]]:
    """Linhas no formato 'epoch|ip|jail' (geradas pela ação charles-log do fail2ban)."""
    bans: list[dict[str, Any]] = []
    for line in text.splitlines():
        parts = line.strip().split("|")
        if len(parts) != 3:
            continue
        stamp, raw_ip, jail = parts
        try:
            when = int(stamp)
            parsed = ipaddress.ip_address(raw_ip)
        except ValueError:
            continue
        # IPv4 "mapeado" em IPv6 vira IPv4 puro (a formatação muda entre versões do Python).
        mapped = parsed.ipv4_mapped if isinstance(parsed, ipaddress.IPv6Address) else None
        ip = str(mapped or parsed)
        if not JAIL_RE.fullmatch(jail) or not (now - BAN_MAX_AGE_SECONDS <= when <= now + 60):
            continue
        bans.append({"ip": ip, "jail": jail, "banned_at": when})
    return bans[-MAX_BANS:]


def read_bans(path: Path | None, now: float, tail_bytes: int = 64 * 1024) -> list[dict[str, Any]]:
    if path is None:
        return []
    try:
        with path.open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - tail_bytes))
            data = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return []
    if size > tail_bytes:
        data = data.split("\n", 1)[-1]  # descarta a primeira linha (provavelmente cortada)
    return parse_bans(data, now)


# ------------------------------------------------------------------- Claude
def _boot_time(proc_root: Path) -> float | None:
    try:
        for line in (proc_root / "stat").read_text().splitlines():
            if line.startswith("btime "):
                return float(line.split()[1])
    except OSError:
        return None
    return None


def _is_claude(cmdline: list[str]) -> bool:
    for arg in cmdline[:2]:
        base = Path(arg).name
        if base == "claude" or "claude-code" in arg:
            return True
    return False


def find_assistant(proc_root: Path, uid: int) -> dict[str, Any]:
    """Procura um processo 'claude' do usuário indicado e informa desde quando roda."""
    ticks = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
    boot = _boot_time(proc_root)
    oldest: float | None = None
    found = False
    for entry in proc_root.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if entry.stat().st_uid != uid:
                continue
            cmdline = [a for a in (entry / "cmdline").read_bytes().decode(errors="replace").split("\0") if a]
            if not _is_claude(cmdline):
                continue
            found = True
            stat = (entry / "stat").read_text()
            start_ticks = int(stat.rsplit(")", 1)[1].split()[19])
            if boot is not None:
                started = boot + start_ticks / ticks
                oldest = started if oldest is None else min(oldest, started)
        except (OSError, ValueError, IndexError):
            continue
    return {"running": found, "since": oldest if found else None}


# ------------------------------------------------------------------ HMAC
RESPONSE_SIGNATURE_VERSION = "charles-resp-v1"


def sign(key: bytes, method: str, path: str, timestamp: int, nonce: str) -> str:
    message = f"{method.upper()}\n{path}\n{timestamp}\n{nonce}".encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def sign_response(key: bytes, method: str, path: str, nonce: str, status: int, timestamp: int, body: bytes) -> str:
    """Assinatura da resposta: igual à de core/src/charles_core/infrastructure/agents.py."""
    digest = hashlib.sha256(body).hexdigest()
    message = f"{RESPONSE_SIGNATURE_VERSION}\n{method.upper()}\n{path}\n{nonce}\n{status}\n{timestamp}\n{digest}"
    return hmac.new(key, message.encode(), hashlib.sha256).hexdigest()


@dataclass
class ReplayGuard:
    window: float = 2 * MAX_SKEW_SECONDS
    _seen: dict[str, float] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def first_use(self, nonce: str, now: float) -> bool:
        with self._lock:
            for old in [n for n, t in self._seen.items() if t < now - self.window]:
                del self._seen[old]
            if nonce in self._seen or len(self._seen) > 50_000:
                return False
            self._seen[nonce] = now
            return True


def verify_request(key: bytes, method: str, path: str, headers: Any, now: float, guard: ReplayGuard) -> str | None:
    """Retorna None se a requisição é legítima, ou o motivo da recusa."""
    try:
        timestamp = int(headers.get("X-Charles-Timestamp", ""))
    except ValueError:
        return "carimbo de tempo ausente"
    nonce = headers.get("X-Charles-Nonce", "")
    signature = headers.get("X-Charles-Signature", "")
    if abs(now - timestamp) > MAX_SKEW_SECONDS:
        return "relógio fora da janela (verifique NTP)"
    if not NONCE_RE.fullmatch(nonce):
        return "nonce inválido"
    expected = sign(key, method, path, timestamp, nonce)
    if not hmac.compare_digest(expected, signature):
        return "assinatura inválida"
    if not guard.first_use(nonce, now):
        return "requisição repetida (replay)"
    return None


# ------------------------------------------------------------------ agente
@dataclass
class AgentConfig:
    node: str
    key: bytes
    bind: str = "127.0.0.1"
    port: int = 9101
    bans_file: Path | None = None
    assistant_uid: int | None = None
    allowed_peers: frozenset[str] = frozenset()
    proc_root: Path = Path("/proc")


class Agent:
    def __init__(self, config: AgentConfig) -> None:
        self.config = config
        self.guard = ReplayGuard()

    def snapshot(self, now: float | None = None) -> dict[str, Any]:
        now = time.time() if now is None else now
        cfg = self.config
        assistant = find_assistant(cfg.proc_root, cfg.assistant_uid) if cfg.assistant_uid is not None else None
        return {
            "version": VERSION,
            "node": cfg.node,
            "collected_at": now,
            "connections": read_connections(cfg.proc_root),
            "bans": read_bans(cfg.bans_file, now),
            "assistant": assistant,
        }


MAX_CONCURRENT_REQUESTS = 8


def make_handler(agent: Agent, max_concurrent: int = MAX_CONCURRENT_REQUESTS) -> type[BaseHTTPRequestHandler]:
    # O servidor cria uma thread por conexão. Num Pi de 1 GB, um teto evita que uma enxurrada de
    # conexões (de quem passou pelo firewall) esgote a memória: acima dele, 503 na hora.
    slots = threading.BoundedSemaphore(max_concurrent) if max_concurrent > 0 else None

    class Handler(BaseHTTPRequestHandler):
        server_version = "charles-agent"
        sys_version = ""
        timeout = 5

        def log_message(self, format: str, *args: Any) -> None:
            return  # sucesso não é logado (poupa o cartão SD); falhas são logadas em _deny

        def _send(
            self, status: int, body: bytes, content_type: str = "application/json", nonce: str | None = None
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if nonce is not None:
                # Só assinamos respostas a requisições já autenticadas: o agente não vira um
                # "assinador" para quem não tem a chave.
                ts = int(time.time())
                sig = sign_response(agent.config.key, "GET", SNAPSHOT_PATH, nonce, status, ts, body)
                self.send_header("X-Charles-Response-Timestamp", str(ts))
                self.send_header("X-Charles-Response-Signature", sig)
            self.end_headers()
            self.wfile.write(body)

        def _deny(self, status: int, reason: str) -> None:
            log.warning("requisição recusada: %s (de %s)", reason, self.client_address[0])
            self._send(status, json.dumps({"error": reason}).encode())

        def do_GET(self) -> None:
            if slots is None or not slots.acquire(blocking=False):
                self._send(503, b'{"error":"ocupado"}')
                return
            try:
                self._handle_get()
            finally:
                slots.release()

        def _handle_get(self) -> None:
            peer = self.client_address[0]
            if agent.config.allowed_peers and peer not in agent.config.allowed_peers:
                self._deny(403, "origem não autorizada")
                return
            if self.path == "/healthz":
                self._send(200, b"ok", "text/plain")
                return
            if self.path != SNAPSHOT_PATH:
                self._send(404, b'{"error":"not found"}')
                return
            reason = verify_request(agent.config.key, "GET", SNAPSHOT_PATH, self.headers, time.time(), agent.guard)
            if reason is not None:
                self._deny(401, reason)
                return
            nonce = self.headers.get("X-Charles-Nonce", "")
            try:
                body = json.dumps(agent.snapshot(), separators=(",", ":")).encode()
            except Exception:  # pragma: no cover - nunca derrubar o agente
                log.exception("falha ao coletar dados")
                self._send(500, b'{"error":"falha interna"}', nonce=nonce)
                return
            self._send(200, body, nonce=nonce)

        def _not_allowed(self) -> None:
            self._send(405, b'{"error":"method not allowed"}')

        do_POST = do_PUT = do_DELETE = do_PATCH = _not_allowed  # noqa: N815

    return Handler


def load_config(env: dict[str, str]) -> AgentConfig:
    node = env.get("CHARLES_AGENT_NODE", "")
    if not NODE_RE.fullmatch(node):
        raise SystemExit("CHARLES_AGENT_NODE inválido ou ausente (ex.: backend)")
    credentials = env.get("CREDENTIALS_DIRECTORY", "")
    key_file = Path(env.get("CHARLES_AGENT_KEY_FILE") or (Path(credentials) / "agent-key" if credentials else ""))
    try:
        key = key_file.read_text(encoding="utf-8").strip().encode()
    except OSError as exc:
        raise SystemExit(f"não consegui ler a chave do agente em {key_file}: {exc}") from exc
    if len(key) < 32:
        raise SystemExit("chave do agente curta demais (use: openssl rand -hex 32)")

    uid = None
    user = env.get("CHARLES_AGENT_ASSISTANT_USER", "").strip()
    if user:
        try:
            uid = pwd.getpwnam(user).pw_uid
        except KeyError as exc:
            raise SystemExit(f"usuário do assistente não existe: {user}") from exc

    peers = frozenset(p.strip() for p in env.get("CHARLES_AGENT_ALLOWED_PEERS", "").split(",") if p.strip())
    for peer in peers:
        ipaddress.ip_address(peer)
    bans = env.get("CHARLES_AGENT_BANS_FILE", "/var/lib/charles-security/bans.log").strip()
    return AgentConfig(
        node=node,
        key=key,
        bind=env.get("CHARLES_AGENT_BIND", "127.0.0.1"),
        port=int(env.get("CHARLES_AGENT_PORT", "9101")),
        bans_file=Path(bans) if bans else None,
        assistant_uid=uid,
        allowed_peers=peers,
    )


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s", stream=sys.stdout)
    config = load_config(dict(os.environ))
    agent = Agent(config)
    server = ThreadingHTTPServer((config.bind, config.port), make_handler(agent))
    server.daemon_threads = True
    log.info("agente '%s' ouvindo em %s:%d", config.node, config.bind, config.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
