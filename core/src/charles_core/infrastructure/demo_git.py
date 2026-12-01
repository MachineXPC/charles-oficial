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

_MISSAO = """diff --git a/README.md b/README.md
index 6666666..7777777 100644
--- a/README.md
+++ b/README.md
@@ -1,3 +1,3 @@
 # Charles
-Painel do homelab.
+Painel do homelab com agentes e PARAR em toda janela.

"""

DIFFS = {"refactor-api": _API, "web-hud": _WEB}
# Toda worktree de missão na demo muda o README: com duas missões ativas, o aviso de conflito
# (MIS-13) aparece sem preparar nada.
DIFF_MISSAO = _MISSAO
LOG_DEMO = [
    f"{'2' * 40}\0{1764300000}\0Daniel\0Etapa 2h: consulta da auditoria\n",
    f"{'3' * 40}\0{1764200000}\0Daniel\0Etapa 2g: agendador mínimo\n",
]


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
        self._preparados: dict[str, list[str]] = {}
        self._commits: dict[str, list[str]] = {}
        self._trava = threading.Lock()

    def _blocos_de(self, repo: str) -> list[str]:
        nome = PurePath(repo).name
        padrao = DIFF_MISSAO if nome.startswith("missao-") else ""
        return self._estado.setdefault(repo, _blocos(DIFFS.get(nome, padrao)))

    def diff(self, repo: str) -> str:
        with self._trava:
            return _juntar(self._preparados.get(repo, []) + self._blocos_de(repo))

    def aplicar(self, repo: str, patch: str, *, reverso: bool, indice: bool = False) -> None:
        with self._trava:
            blocos = self._blocos_de(repo)
            preparados = self._preparados.setdefault(repo, [])
            origem, destino = (preparados, blocos) if indice and reverso else (blocos, preparados)
            if not indice and not reverso:
                raise ConflictError("A demonstração só sabe desfazer trechos.")
            if patch not in origem:
                raise ConflictError("git apply falhou: o trecho não se aplica.")
            origem.remove(patch)
            if indice:
                destino.append(patch)  # stage/unstage move o trecho; rejeitar (sem índice) só tira

    # ------------------------------------------------------------ Oficina (dados fixos)
    def diff_stage(self, repo: str, *, preparado: bool) -> str:
        with self._trava:
            return _juntar(self._preparados.get(repo, []) if preparado else self._blocos_de(repo))

    def status(self, repo: str) -> str:
        with self._trava:
            prep = {b.split(" b/", 1)[1].split("\n", 1)[0] for b in self._preparados.get(repo, [])}
            soltos = {b.split(" b/", 1)[1].split("\n", 1)[0] for b in self._blocos_de(repo)}
        return "".join(f"{'M' if c in prep else ' '}{'M' if c in soltos else ' '} {c}\0" for c in sorted(prep | soltos))

    def branches(self, repo: str) -> tuple[str | None, list[str]]:
        atual = f"agent/{PurePath(repo).name}"
        return atual, sorted({"main", atual})

    def log(self, repo: str, limite: int) -> str:
        with self._trava:
            return "".join((self._commits.get(repo, []) + LOG_DEMO)[:limite])

    def blame(self, repo: str, caminho: str) -> str:
        return "".join(f"a1b2c3d4\t(Daniel\t2026-11-20\t{i})linha {i} de {caminho}\n" for i in range(1, 6))

    def worktrees(self, repo: str) -> str:
        nome = PurePath(repo).name
        principal = f"worktree /demo/charles-v1\nHEAD {'0' * 40}\nbranch refs/heads/main\n"
        return f"{principal}\nworktree {repo}\nHEAD {'1' * 40}\nbranch refs/heads/agent/{nome}\n"

    def commit(self, repo: str, mensagem: str, autor: str, email: str) -> str:
        with self._trava:
            if not self._preparados.get(repo):
                raise ConflictError("Nada preparado para o commit.")
            self._preparados[repo] = []
            sha = hashlib.sha1(f"{repo}{mensagem}{len(self._commits.get(repo, []))}".encode(), usedforsecurity=False)
            linha = f"{sha.hexdigest()}\0{int(datetime.now(UTC).timestamp())}\0{autor}\0{mensagem.splitlines()[0]}\n"
            self._commits.setdefault(repo, []).insert(0, linha)
            return sha.hexdigest()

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
