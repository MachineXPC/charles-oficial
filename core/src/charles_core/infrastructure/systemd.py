"""Status e reinício de units via systemctl. O Core NÃO é root: quem autoriza o reinício é a
regra do polkit (deploy/backend/polkit-50-charles.rules), só para as units da lista."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from datetime import UTC, datetime

from ..domain.errors import PermissionDeniedError, UpstreamUnavailableError
from ..domain.services import CATALOG, ManagedService, ServiceState, ServiceStatus

log = logging.getLogger(__name__)
SYSTEMCTL = "/usr/bin/systemctl"
SELF_UNIT = "charles-core.service"
SYSTEMCTL_TIMEOUT = 10.0


def parse_show(output: str, catalog: Sequence[ManagedService] = CATALOG) -> dict[str, ServiceStatus]:
    """Interpreta 'systemctl show' (blocos KEY=valor separados por linha em branco)."""
    by_unit = {s.unit: s for s in catalog}
    result: dict[str, ServiceStatus] = {}
    for block in output.strip().split("\n\n"):
        props = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        service = by_unit.get(props.get("Id", ""))
        if service is None:
            continue
        since = None
        stamp = props.get("ActiveEnterTimestamp", "")
        if stamp.startswith("@") and stamp[1:].isdigit() and int(stamp[1:]) > 0:
            since = datetime.fromtimestamp(int(stamp[1:]), UTC)
        restarts = props.get("NRestarts", "")
        result[service.unit] = ServiceStatus(
            service=service,
            state=ServiceState.parse(props.get("ActiveState", "")),
            sub_state=props.get("SubState", "")[:20],
            since=since,
            restarts=int(restarts) if restarts.isdigit() else None,
        )
    return result


class SystemdServiceManager:
    def __init__(self, catalog: Sequence[ManagedService] = CATALOG, restart_delay: float = 0.8) -> None:
        self._units = {s.unit for s in catalog}
        self._delay = restart_delay
        self._pending: set[asyncio.Task[None]] = set()

    async def _run(self, *args: str) -> tuple[int, str]:
        process = await asyncio.create_subprocess_exec(
            SYSTEMCTL,
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "SYSTEMD_PAGER": ""},
        )
        try:
            async with asyncio.timeout(SYSTEMCTL_TIMEOUT):
                out, _ = await process.communicate()
        except TimeoutError as exc:
            process.kill()
            raise UpstreamUnavailableError("systemd", "systemctl não respondeu") from exc
        return process.returncode or 0, out.decode(errors="replace")

    async def status(self, units: Sequence[str]) -> dict[str, ServiceStatus]:
        wanted = [u for u in units if u in self._units]
        code, out = await self._run(
            "show", "--timestamp=unix", "-p", "Id,ActiveState,SubState,ActiveEnterTimestamp,NRestarts", *wanted
        )
        if code != 0:
            raise UpstreamUnavailableError("systemd", out.strip()[:200] or f"código {code}")
        return parse_show(out)

    async def restart(self, unit: str) -> None:
        if unit not in self._units:  # segunda barreira, além do catálogo e do polkit
            raise PermissionDeniedError("Serviço fora da lista do Charles.")
        if unit == SELF_UNIT:
            # O Core reiniciando a si mesmo: agenda para depois de a resposta HTTP sair.
            task = asyncio.create_task(self._restart_later(unit))
            self._pending.add(task)
            task.add_done_callback(self._pending.discard)
            return
        # Demais serviços: na hora, para uma recusa do polkit aparecer como erro para quem pediu.
        code, out = await self._run("--no-block", "restart", unit)
        if code != 0:
            raise PermissionDeniedError(_refusal(out))

    async def _restart_later(self, unit: str) -> None:
        await asyncio.sleep(self._delay)
        code, out = await self._run("--no-block", "restart", unit)
        if code != 0:
            log.error("reinício de %s recusado: %s", unit, _refusal(out))


def _refusal(output: str) -> str:
    text = output.strip()[:200]
    if "denied" in text.lower() or "interactive authentication required" in text.lower():
        return "O sistema recusou o reinício: confira a regra do polkit (/etc/polkit-1/rules.d/50-charles.rules)."
    return f"systemctl falhou: {text or 'sem detalhes'}"
