"""GitPort de demonstração: diffs fixos por agente, em memória (modo demo e testes da API).

Rejeitar um trecho tira o trecho do diff; checkpoints guardam a lista de trechos daquele momento e
restaurar volta a ela. É o bastante para a Cabine ser explorada sem worktree de verdade."""

from __future__ import annotations

import hashlib
import threading
from datetime import UTC, datetime
from pathlib import PurePath

from ..application.ports import Checkpoint
from ..domain.errors import ConflictError

_API = """diff --git a/core/api/agentes.py b/core/api/agentes.py
index 1111111..2222222 100644
--- a/core/api/agentes.py
+++ b/core/api/agentes.py
@@ -10,7 +10,8 @@ from fastapi import APIRouter
 router = APIRouter(prefix="/api/v1")


-def listar():
+def listar(limite: int = 50):
+    \"\"\"Lista os agentes (no máximo `limite`).\"\"\"
     return servico.lista()


@@ -40,6 +41,9 @@ def decidir(decisao_id: int):
     d = servico.decisao(decisao_id)
     if d is None:
         raise NotFound()
+    # TOKEN=ghp_demoDemoDemoDemoDemoDemoDemoDemo1234 (o painel esconde segredos no diff)
+    if d.expirada:
+        raise Conflito("expirou")
     return d
diff --git a/core/api/novo_teste.py b/core/api/novo_teste.py
new file mode 100644
index 0000000..3333333
--- /dev/null
+++ b/core/api/novo_teste.py
@@ -0,0 +1,3 @@
+def test_listar_respeita_limite():
+    assert len(listar(limite=1)) <= 1
+    assert listar() is not None
"""

_WEB = """diff --git a/web/js/paineis/agentes.js b/web/js/paineis/agentes.js
index 4444444..5555555 100644
--- a/web/js/paineis/agentes.js
+++ b/web/js/paineis/agentes.js
@@ -1,4 +1,5 @@
 import { el } from '../dom.js';
+import { tempo } from '../format.js';

 export function montar(raiz) {
   raiz.replaceChildren(el('h2', {}, 'Agentes'));
"""

DIFFS = {"refactor-api": _API, "web-hud": _WEB}


def _blocos(texto: str) -> list[str]:
    """Separa o diff em [cabeçalho do arquivo + um trecho] (cada item é um patch aplicável)."""
    saida: list[str] = []
    for arq in texto.split("diff --git ")[1:]:
        cab, _, resto = ("diff --git " + arq).partition("\n@@")
        for trecho in ("@@" + resto).split("\n@@"):
            corpo = trecho if trecho.startswith("@@") else "@@" + trecho
            saida.append(cab + "\n" + corpo.rstrip("\n") + "\n")
    return saida


def _juntar(blocos: list[str]) -> str:
    """Volta a um diff só, sem repetir o cabeçalho de arquivo em trechos seguidos."""
    saida: list[str] = []
    ultimo_cab = None
    for b in blocos:
        cab, _, trecho = b.partition("\n@@")
        if cab != ultimo_cab:
            saida.append(cab + "\n")
            ultimo_cab = cab
        saida.append("@@" + trecho)
    return "".join(saida)


class GitDemo:
    def __init__(self) -> None:
        self._estado: dict[str, list[str]] = {}
        self._checkpoints: dict[str, list[tuple[Checkpoint, list[str]]]] = {}
        self._trava = threading.Lock()

    def _blocos_de(self, repo: str) -> list[str]:
        nome = PurePath(repo).name
        return self._estado.setdefault(repo, _blocos(DIFFS.get(nome, "")))

    def diff(self, repo: str) -> str:
        with self._trava:
            return _juntar(self._blocos_de(repo))

    def aplicar(self, repo: str, patch: str, *, reverso: bool) -> None:
        with self._trava:
            blocos = self._blocos_de(repo)
            if not reverso:
                raise ConflictError("A demonstração só sabe desfazer trechos.")
            if patch not in blocos:
                raise ConflictError("git apply falhou: o trecho não se aplica.")
            blocos.remove(patch)

    def checkpoint(self, repo: str, ref: str, rotulo: str) -> str:
        with self._trava:
            blocos = list(self._blocos_de(repo))
            sha = hashlib.sha1(("".join(blocos) + ref).encode(), usedforsecurity=False).hexdigest()
            lista = self._checkpoints.setdefault(repo, [])
            lista[:] = [c for c in lista if c[0].ref != ref]
            lista.append((Checkpoint(ref, sha, datetime.now(UTC), rotulo), blocos))
            return sha

    def checkpoints(self, repo: str, prefixo: str) -> list[Checkpoint]:
        with self._trava:
            return [c for c, _ in reversed(self._checkpoints.get(repo, [])) if c.ref.startswith(prefixo)]

    def restaurar(self, repo: str, ref: str) -> None:
        with self._trava:
            for c, blocos in self._checkpoints.get(repo, []):
                if c.ref == ref:
                    self._estado[repo] = list(blocos)
                    return
            raise ConflictError("Checkpoint não encontrado.")
