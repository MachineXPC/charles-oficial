"""Leitores de código para o grafo da Cabine (CAB-12): adaptadores da LeitorCodigoPort.

- `LeitorCodigoDisco`: percorre a worktree sem seguir links simbólicos (o agente escreve na
  worktree e poderia apontar um link para fora), sem ocultos, só extensões de código, arquivo até
  TAMANHO_MAX, até ARQUIVOS_MAX arquivos e um prazo total. Roda como o usuário do Core: se a
  worktree for de outro usuário sem leitura para o Core, os arquivos somem do grafo (NÃO VALIDADO
  no hardware, mesma questão do `git_cli` nas worktrees reais).
- `LeitorCodigoDemo`: um pequeno repositório fixo para o `make demo`."""

from __future__ import annotations

import os
import time
from pathlib import Path

from ..domain.grafo_codigo import ARQUIVOS_MAX, PASTAS_IGNORADAS, TAMANHO_MAX, ler_este

PRAZO_S = 5.0


class LeitorCodigoDisco:
    def ler(self, raiz: Path) -> tuple[dict[str, str], bool]:
        inicio = time.monotonic()
        lidos: dict[str, str] = {}
        for pasta, subpastas, arquivos in os.walk(raiz, followlinks=False):
            subpastas[:] = sorted(s for s in subpastas if not s.startswith(".") and s not in PASTAS_IGNORADAS)
            for nome in sorted(arquivos):
                caminho = Path(pasta) / nome
                rel = caminho.relative_to(raiz).as_posix()
                if not ler_este(rel):
                    continue
                if len(lidos) >= ARQUIVOS_MAX or time.monotonic() - inicio > PRAZO_S:
                    return lidos, True
                texto = _ler(caminho)
                if texto is not None:
                    lidos[rel] = texto
        return lidos, False


def _ler(caminho: Path) -> str | None:
    try:
        if caminho.is_symlink() or not caminho.is_file() or caminho.stat().st_size > TAMANHO_MAX:
            return None
        dados = caminho.read_bytes()
    except OSError:
        return None
    if b"\x00" in dados[:1024]:
        return None
    return dados.decode("utf-8", errors="replace")


_DEMO = {
    "core/app.py": "from core import rotas\nfrom core.servicos import agentes\n",
    "core/__init__.py": "",
    "core/rotas.py": "from .servicos import agentes, missoes\nimport json\n",
    "core/servicos/__init__.py": "",
    "core/servicos/agentes.py": "from ..dominio import risco\n",
    "core/servicos/missoes.py": "from ..dominio import risco\nfrom . import agentes\n",
    "core/dominio/__init__.py": "",
    "core/dominio/risco.py": "import re\n",
    "core/quebrado.py": "def (:\n",  # erro de sintaxe: contado, nunca executado
    "web/js/main.js": 'import { api } from "./api.js";\nimport "./barra.js";\n',
    "web/js/api.js": 'export const api = () => fetch("/api");\n',
    "web/js/barra.js": 'import { api } from "./api.js";\nconst x = await import("./paleta.js");\n',
    "web/js/paleta.js": 'import fora from "../../../fora.js";\n',
}


class LeitorCodigoDemo:
    def ler(self, raiz: Path) -> tuple[dict[str, str], bool]:
        return dict(_DEMO), False
