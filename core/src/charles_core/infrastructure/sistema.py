"""Leituras simples da máquina onde o Core roda (somente leitura, sem processo externo)."""

from __future__ import annotations

from pathlib import Path

MEMINFO = Path("/proc/meminfo")


def ram_total_mb(meminfo: Path = MEMINFO) -> int | None:
    """MemTotal do Linux, em MB. Fora do Linux (ou sem permissão), None: sem medida, sem sugestão."""
    try:
        for linha in meminfo.read_text(encoding="ascii").splitlines():
            if linha.startswith("MemTotal:"):
                return int(linha.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        return None
    return None
