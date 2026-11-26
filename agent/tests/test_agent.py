from __future__ import annotations

import os
import threading
import time
from collections.abc import Iterator
from email.message import Message
from pathlib import Path
from typing import Any

import httpx
import pytest

import charles_agent as ag
from charles_core.domain.network import Direction
from charles_core.infrastructure.agents import AgentEndpoint, HttpAgentGateway, signed_headers

KEY = b"0" * 64

PROC_TCP = """\
  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode
   0: 00000000:01BB 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 1 1
   1: 0A01A8C0:01BB 0B01A8C0:C5D1 01 00000000:00000000 00:00000000 00000000     0        0 2 1
   2: 0A01A8C0:D431 0A684FA0:01BB 01 00000000:00000000 00:00000000 00000000  1000        0 3 1
   3: 0100007F:1F90 0100007F:D000 01 00000000:00000000 00:00000000 00000000  1000        0 4 1
   4: 0A01A8C0:D432 08080808:0035 06 00000000:00000000 00:00000000 00000000  1000        0 5 1
   5: linha quebrada
"""

PROC_TCP6 = """\
  sl  local_address                         remote_address                        st
   0: 0000000000000000FFFF00000A01A8C0:D500 0000000000000000FFFF000001010101:01BB 01 0
   1: 00000000000000000000000001000000:0050 00000000000000000000000000000000:0000 0A 0
"""


def _headers(values: dict[str, str]) -> Message:
    msg = Message()
    for k, v in values.items():
        msg[k] = v
    return msg


class TestProcNet:
    def test_decode_ipv4_and_ipv6(self) -> None:
        assert ag.decode_address("0100007F:1F90") == ("127.0.0.1", 8080)
        assert ag.decode_address("0000000000000000FFFF000001010101:01BB") == ("1.1.1.1", 443)
        assert ag.decode_address("00000000000000000000000001000000:0050") == ("::1", 80)

    def test_summarize_directions_and_filters(self) -> None:
        sockets = ag.parse_proc_net(PROC_TCP) + ag.parse_proc_net(PROC_TCP6)
        conns = ag.summarize_connections(sockets)
        assert {"remote_ip": "192.168.1.11", "remote_port": 50641, "local_port": 443, "direction": "inbound"} in conns
        assert {"remote_ip": "160.79.104.10", "remote_port": 443, "local_port": 54321, "direction": "outbound"} in conns
        assert {"remote_ip": "1.1.1.1", "remote_port": 443, "local_port": 54528, "direction": "outbound"} in conns
        assert all(c["remote_ip"] != "127.0.0.1" for c in conns)  # loopback ignorado
        assert all(c["remote_ip"] != "8.8.8.8" for c in conns)  # estado TIME_WAIT ignorado


class TestBans:
    def test_parse_rejects_garbage(self) -> None:
        now = 1_800_000_000
        text = "\n".join(
            [
                f"{now - 10}|203.0.113.9|sshd",
                f"{now - 5}|não-é-ip|sshd",
                f"{now - 5}|10.0.0.1|sshd; rm -rf /",
                f"{now - 10 * 86400}|10.0.0.2|sshd",
                "lixo",
                f"{now}|::ffff:10.0.0.3|recidive",
            ]
        )
        bans = ag.parse_bans(text, now)
        assert [b["ip"] for b in bans] == ["203.0.113.9", "10.0.0.3"]

    def test_read_tail_of_big_file(self, tmp_path: Path) -> None:
        path = tmp_path / "bans.log"
        now = int(time.time())
        path.write_text("".join(f"{now}|10.0.{i // 250}.{i % 250 + 1}|sshd\n" for i in range(5000)))
        bans = ag.read_bans(path, now, tail_bytes=4096)
        assert 0 < len(bans) <= 500 and bans[-1]["ip"] == "10.0.19.250"
        assert ag.read_bans(tmp_path / "nao-existe", now) == []


class TestHmac:
    def test_core_signature_is_accepted_once(self) -> None:
        now = time.time()
        headers = _headers(signed_headers(KEY, "GET", ag.SNAPSHOT_PATH, now=lambda: now))
        guard = ag.ReplayGuard()
        assert ag.verify_request(KEY, "GET", ag.SNAPSHOT_PATH, headers, now, guard) is None
        assert "replay" in (ag.verify_request(KEY, "GET", ag.SNAPSHOT_PATH, headers, now, guard) or "")

    def test_wrong_key_path_or_clock(self) -> None:
        now = time.time()
        headers = _headers(signed_headers(KEY, "GET", ag.SNAPSHOT_PATH, now=lambda: now))
        assert ag.verify_request(b"1" * 64, "GET", ag.SNAPSHOT_PATH, headers, now, ag.ReplayGuard())
        assert ag.verify_request(KEY, "GET", "/outra", headers, now, ag.ReplayGuard())
        assert "relógio" in (
            ag.verify_request(KEY, "GET", ag.SNAPSHOT_PATH, headers, now + 120, ag.ReplayGuard()) or ""
        )


class TestAssistant:
    def test_finds_claude_process(self, tmp_path: Path) -> None:
        proc = tmp_path / "proc"
        (proc / "stat").parent.mkdir(parents=True)
        (proc / "stat").write_text("cpu 1 2 3\nbtime 1700000000\n")
        mine = proc / "4242"
        mine.mkdir()
        (mine / "cmdline").write_bytes(b"/home/charles/.local/bin/claude\0--continue\0")
        fields = ["S"] + ["0"] * 18 + ["10000"] + ["0"] * 10
        (mine / "stat").write_text("4242 (claude) " + " ".join(fields))
        other = proc / "4343"
        other.mkdir()
        (other / "cmdline").write_bytes(b"/usr/bin/bash\0")
        (other / "stat").write_text("4343 (bash) " + " ".join(fields))
        result = ag.find_assistant(proc, os.getuid())
        assert result["running"] is True
        assert result["since"] == pytest.approx(1_700_000_000 + 10000 / os.sysconf("SC_CLK_TCK"))
        assert ag.find_assistant(proc, os.getuid() + 12345)["running"] is False


class TestConfig:
    def test_load_config_validation(self, tmp_path: Path) -> None:
        key = tmp_path / "agent-key"
        key.write_text("a" * 64)
        cfg = ag.load_config(
            {
                "CHARLES_AGENT_NODE": "display",
                "CREDENTIALS_DIRECTORY": str(tmp_path),
                "CHARLES_AGENT_ALLOWED_PEERS": "192.168.1.10",
            }
        )
        assert cfg.node == "display" and cfg.allowed_peers == {"192.168.1.10"}
        with pytest.raises(SystemExit):
            ag.load_config({"CHARLES_AGENT_NODE": "../x", "CHARLES_AGENT_KEY_FILE": str(key)})
        key.write_text("curta")
        with pytest.raises(SystemExit, match="curta"):
            ag.load_config({"CHARLES_AGENT_NODE": "display", "CHARLES_AGENT_KEY_FILE": str(key)})


@pytest.fixture
def running_agent(tmp_path: Path) -> Iterator[tuple[str, ag.Agent]]:
    proc = tmp_path / "proc"
    (proc / "net").mkdir(parents=True)
    (proc / "net" / "tcp").write_text(PROC_TCP)
    bans = tmp_path / "bans.log"
    bans.write_text(f"{int(time.time())}|45.155.205.233|sshd\n")
    agent = ag.Agent(ag.AgentConfig(node="backend", key=KEY, port=0, bans_file=bans, proc_root=proc))
    server = ag.ThreadingHTTPServer(("127.0.0.1", 0), ag.make_handler(agent))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}", agent
    server.shutdown()
    server.server_close()


async def test_core_gateway_talks_to_real_agent(running_agent: tuple[str, ag.Agent]) -> None:
    url, _ = running_agent
    async with httpx.AsyncClient(trust_env=False) as http:
        snapshot = await HttpAgentGateway(http, [AgentEndpoint("backend", url, KEY)]).snapshot("backend")
        assert snapshot.node == "backend"
        assert any(c.direction is Direction.INBOUND and c.remote_ip == "192.168.1.11" for c in snapshot.connections)
        assert snapshot.bans[0].ip == "45.155.205.233"

        unsigned = await http.get(url + ag.SNAPSHOT_PATH)
        assert unsigned.status_code == 401
        assert (await http.get(url + "/healthz")).text == "ok"
        assert (await http.post(url + ag.SNAPSHOT_PATH)).status_code == 405
        assert "Python" not in (await http.get(url + "/healthz")).headers.get("server", "")


async def test_wrong_node_name_is_rejected(running_agent: tuple[str, ag.Agent]) -> None:
    from charles_core.domain.errors import UpstreamUnavailableError

    url, _ = running_agent
    async with httpx.AsyncClient(trust_env=False) as http:
        with pytest.raises(UpstreamUnavailableError, match="outro nome"):
            await HttpAgentGateway(http, [AgentEndpoint("display", url, KEY)]).snapshot("display")


async def test_peer_allowlist(running_agent: tuple[str, ag.Agent]) -> None:
    url, agent = running_agent
    agent.config.allowed_peers = frozenset({"192.168.1.10"})
    async with httpx.AsyncClient(trust_env=False) as http:
        assert (await http.get(url + "/healthz")).status_code == 403


# ------------------------------------------------------------------ respostas assinadas
class TestResponseSignature:
    """O Core só aceita a resposta se ela foi assinada pelo agente para AQUELA requisição."""

    BODY = b'{"version":1,"node":"backend","collected_at":1700000000,"connections":[],"bans":[]}'

    def _gateway(self, handler: Any, now: float) -> tuple[HttpAgentGateway, httpx.AsyncClient]:
        http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        return HttpAgentGateway(http, [AgentEndpoint("backend", "http://agente", KEY)], clock=lambda: now), http

    def _responder(
        self,
        *,
        sign_status: int = 200,
        send_status: int = 200,
        body: bytes | None = None,
        sent_body: bytes | None = None,
        nonce_override: str | None = None,
        ts_offset: int = 0,
        signature: str | None = None,
        unsigned: bool = False,
    ) -> Any:
        payload = body if body is not None else self.BODY

        def handler(request: httpx.Request) -> httpx.Response:
            nonce = nonce_override or request.headers["X-Charles-Nonce"]
            ts = int(request.headers["X-Charles-Timestamp"]) + ts_offset
            sig = signature or ag.sign_response(KEY, "GET", ag.SNAPSHOT_PATH, nonce, sign_status, ts, payload)
            headers = {} if unsigned else {"X-Charles-Response-Timestamp": str(ts), "X-Charles-Response-Signature": sig}
            return httpx.Response(send_status, content=sent_body if sent_body is not None else payload, headers=headers)

        return handler

    async def _snapshot(self, handler: Any) -> Any:
        now = time.time()
        gateway, http = self._gateway(handler, now)
        async with http:
            return await gateway.snapshot("backend")

    def test_agent_and_core_compute_the_same_signature(self) -> None:
        from charles_core.infrastructure.agents import sign_response

        args = (KEY, "GET", ag.SNAPSHOT_PATH, "ab" * 16, 200, 1_700_000_000, self.BODY)
        assert ag.sign_response(*args) == sign_response(*args)

    async def test_legitimate_response(self) -> None:
        snap = await self._snapshot(self._responder())
        assert snap.node == "backend"

    @pytest.mark.parametrize(
        ("kwargs", "reason"),
        [
            ({"sent_body": BODY.replace(b'"bans":[]', b'"bans":[{}]')}, "assinatura da resposta inválida"),
            ({"signature": "0" * 64}, "assinatura da resposta inválida"),
            ({"nonce_override": "cd" * 16}, "assinatura da resposta inválida"),  # resposta de OUTRA requisição
            ({"ts_offset": -120}, "resposta antiga"),
            ({"sign_status": 500}, "assinatura da resposta inválida"),  # status trocado de 500 para 200
            ({"unsigned": True}, "sem assinatura"),  # agente antigo
        ],
    )
    async def test_tampered_or_foreign_responses_are_rejected(self, kwargs: dict[str, Any], reason: str) -> None:
        from charles_core.domain.errors import UpstreamUnavailableError

        with pytest.raises(UpstreamUnavailableError, match=reason):
            await self._snapshot(self._responder(**kwargs))

    async def test_size_limit_still_applies(self) -> None:
        from charles_core.domain.errors import UpstreamUnavailableError
        from charles_core.infrastructure.agents import MAX_RESPONSE_BYTES

        big = b" " * (MAX_RESPONSE_BYTES + 1)
        with pytest.raises(UpstreamUnavailableError, match="grande demais"):
            await self._snapshot(self._responder(body=big))


async def test_man_in_the_middle_on_real_agent_is_detected(running_agent: tuple[str, ag.Agent]) -> None:
    """Um intermediário repassa a resposta VERDADEIRA do agente real, trocando um IP no corpo."""
    from charles_core.domain.errors import UpstreamUnavailableError

    url, _ = running_agent

    def mitm(request: httpx.Request) -> httpx.Response:
        real = httpx.get(str(request.url), headers=dict(request.headers), trust_env=False)
        forged = real.content.replace(b"45.155.205.233", b"8.8.4.4")
        assert forged != real.content
        return httpx.Response(real.status_code, content=forged, headers=dict(real.headers))

    async with httpx.AsyncClient(transport=httpx.MockTransport(mitm)) as http:
        with pytest.raises(UpstreamUnavailableError, match="adulterada"):
            await HttpAgentGateway(http, [AgentEndpoint("backend", url, KEY)]).snapshot("backend")


def test_concurrency_cap_answers_busy(tmp_path: Path) -> None:
    agent = ag.Agent(ag.AgentConfig(node="backend", key=KEY, port=0, bans_file=None, proc_root=tmp_path))
    server = ag.ThreadingHTTPServer(("127.0.0.1", 0), ag.make_handler(agent, max_concurrent=0))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}"
        assert httpx.get(url + "/healthz", trust_env=False).status_code == 503
    finally:
        server.shutdown()
        server.server_close()
