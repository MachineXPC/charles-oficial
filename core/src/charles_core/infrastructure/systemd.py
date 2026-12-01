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
    def __init__(self, catalog: Sequence[ManagedService] = CATALOG) -> None:
        self._units = {s.unit for s in catalog}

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
            # Espera o processo morto ser recolhido: sem isto fica um zumbi (e um recurso aberto)
            # a cada systemctl travado.
            await process.wait()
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
        """Pede o reinício e devolve só quando o systemd ACEITOU o pedido (job na fila).
        Recusa do polkit → PermissionDeniedError; systemctl travado → UpstreamUnavailableError.
        (O atraso do reinício do próprio Core é decidido em application/services.py.)"""
        if unit not in self._units:  # segunda barreira, além do catálogo e do polkit
            raise PermissionDeniedError("Serviço fora da lista do Charles.")
        code, out = await self._run("--no-block", "restart", unit)
        if code != 0:
            raise PermissionDeniedError(_refusal(out))


def _refusal(output: str) -> str:
    text = output.strip()[:200]
    if "denied" in text.lower() or "interactive authentication required" in text.lower():
        return "O sistema recusou o reinício: confira a regra do polkit (/etc/polkit-1/rules.d/50-charles.rules)."
    return f"systemctl falhou: {text or 'sem detalhes'}"
