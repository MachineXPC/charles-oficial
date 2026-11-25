#!/usr/bin/env python3
"""Gera web/assets/world-110m.json (contornos dos continentes) a partir do TopoJSON do
pacote npm world-atlas (dados Natural Earth, domínio público; pacote sob licença ISC).

Uso:
    npm pack world-atlas@2.0.2 && tar -xzf world-atlas-2.0.2.tgz
    python3 -I scripts/tools/build_world_map.py package/land-110m.json web/assets/world-110m.json

Saída: cada linha de costa como lista plana [lon, lat, lon, lat, ...] com 1 casa decimal —
leve o bastante para o Pi Display desenhar o globo em canvas 2D sem WebGL.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def decode_arcs(topology: dict) -> list[list[float]]:
    transform = topology.get("transform")
    if not transform:
        raise SystemExit("TopoJSON sem 'transform' (esperado arquivo quantizado do world-atlas)")
    (sx, sy), (tx, ty) = transform["scale"], transform["translate"]
    lines: list[list[float]] = []
    for arc in topology["arcs"]:
        x = y = 0
        flat: list[float] = []
        last: tuple[float, float] | None = None
        for dx, dy in arc:
            x += dx
            y += dy
            point = (round(x * sx + tx, 1), round(y * sy + ty, 1))
            if point != last:
                flat.extend(point)
                last = point
        if len(flat) >= 4:
            lines.append(flat)
    return lines


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    source, target = Path(sys.argv[1]), Path(sys.argv[2])
    topology = json.loads(source.read_text(encoding="utf-8"))
    if topology.get("type") != "Topology":
        raise SystemExit("arquivo não é TopoJSON")
    lines = decode_arcs(topology)
    payload = {
        "source": "Natural Earth 1:110m (domínio público) via world-atlas 2.0.2 (ISC)",
        "lines": lines,
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    points = sum(len(line) // 2 for line in lines)
    print(f"{len(lines)} linhas, {points} pontos, {target.stat().st_size // 1024} KB -> {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
