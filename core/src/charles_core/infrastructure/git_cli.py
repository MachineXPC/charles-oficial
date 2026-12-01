"""GitPort real: chama o `git` da máquina com ambiente isolado (V3, ADR-29).

A worktree é do agente, e o agente consegue escrever no `.git/config` dela. Várias chaves de
configuração fazem o git EXECUTAR comandos (fsmonitor, filtros clean/smudge, textconv, diff
externo, hooks…). Então, antes de cada operação:
  1. o ambiente não herda nada: sem config do sistema nem global, sem GIT_DIR/GIT_WORK_TREE do Core;
  2. `-c` desliga hooks e fsmonitor de novo (defesa em profundidade);
  3. a config do repositório é LIDA (`git config --list` não executa nada) e, se tiver qualquer
     chave perigosa, o Core se recusa a mexer ali (falha fechada).
Testado com repositórios temporários; com as worktrees reais dos agentes: NÃO VALIDADO."""

from __future__ import annotations

import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from ..application.ports import Checkpoint
from ..domain.errors import ConflictError, PermissionDeniedError, ValidationFailedError
from ..domain.git import config_perigosa

TIMEOUT = 15.0
SAIDA_MAX = 2_000_000  # bytes de diff lidos; o domínio ainda corta em trechos
NOVOS_MAX = 50  # arquivos ainda não rastreados mostrados como "novos"
NOVO_BYTES_MAX = 200_000

_FORCADO = (
    "-c", "core.hooksPath=/dev/null",
    "-c", "core.fsmonitor=false",
    "-c", "core.quotePath=false",
    "-c", "diff.noprefix=false",
    "-c", "color.ui=false",
    "-c", "user.name=Charles",
    "-c", "user.email=charles@localhost",
)  # fmt: skip


def _ambiente() -> dict[str, str]:
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "LANG": "C.UTF-8",
        "HOME": "/nonexistent",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_OPTIONAL_LOCKS": "0",  # `status`/`diff` não disputam a trava do índice com o agente
    }


class GitCli:
    def __init__(self, git: str = "git") -> None:
        self._git = git

    def _rodar(
        self,
        repo: str,
        *args: str,
        entrada: str | None = None,
        ok: tuple[int, ...] = (0,),
        forcado: tuple[str, ...] = _FORCADO,
    ) -> subprocess.CompletedProcess[bytes]:
        try:
            r = subprocess.run(  # noqa: S603 - argumentos fixos; nada vem de shell
                [self._git, "-C", repo, *forcado, *args],
                input=entrada.encode("utf-8", "surrogateescape") if entrada is not None else None,
                capture_output=True,
                timeout=TIMEOUT,
                env=_ambiente(),
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ConflictError("O git demorou demais e foi interrompido.") from exc
        if r.returncode not in ok:
            erro = r.stderr.decode("utf-8", "replace").strip().splitlines()
            raise ConflictError(f"git {args[0]} falhou: {(erro[-1] if erro else 'sem detalhe')[:200]}")
        return r

    def _seguro(self, repo: str) -> None:
        # Sem os -c do Charles: eles apareceriam na lista (e são justamente as chaves vigiadas).
        r = self._rodar(repo, "config", "--list", ok=(0, 1), forcado=())
        perigosas = config_perigosa(r.stdout.decode("utf-8", "replace").splitlines())
        if perigosas:
            raise PermissionDeniedError(
                "A configuração deste repositório faz o git executar comandos ("
                + ", ".join(perigosas[:5])
                + "). O Charles não mexe nele até isso sair."
            )

    def diff(self, repo: str) -> str:
        self._seguro(repo)
        base = ("diff", "--no-color", "--no-ext-diff", "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/")
        partes = [self._rodar(repo, *base, "HEAD", "--").stdout[:SAIDA_MAX].decode("utf-8", "replace")]
        novos = self._rodar(repo, "ls-files", "--others", "--exclude-standard", "-z").stdout.split(b"\0")
        for bruto in [n for n in novos if n][:NOVOS_MAX]:
            caminho = bruto.decode("utf-8", "surrogateescape")
            completo = Path(repo) / caminho
            # Link simbólico ficaria de fora de propósito: o diff leria o arquivo para onde ele aponta.
            if completo.is_symlink() or not completo.is_file() or completo.stat().st_size > NOVO_BYTES_MAX:
                continue
            r = self._rodar(repo, *base, "--no-index", "--", "/dev/null", caminho, ok=(0, 1))
            partes.append(r.stdout.decode("utf-8", "replace"))
        return "".join(p if p.endswith("\n") or not p else p + "\n" for p in partes)

    def aplicar(self, repo: str, patch: str, *, reverso: bool, indice: bool = False) -> None:
        """Na worktree (rejeitar trecho) ou, com `indice`, só no índice (stage/unstage por trecho)."""
        self._seguro(repo)
        args = ["apply", "--whitespace=nowarn", "--recount"]
        if reverso:
            args.append("--reverse")
        if indice:
            args.append("--cached")
        # --check primeiro: ou aplica inteiro, ou não toca em nada.
        self._rodar(repo, *args, "--check", "-", entrada=patch)
        self._rodar(repo, *args, "-", entrada=patch)

    # ------------------------------------------------------------ Oficina (OFI-08)
    def diff_stage(self, repo: str, *, preparado: bool) -> str:
        """preparado=False: worktree × índice (o que dá para preparar); True: índice × HEAD."""
        self._seguro(repo)
        base = ["diff", "--no-color", "--no-ext-diff", "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/"]
        if preparado:
            base.append("--cached")
        return self._rodar(repo, *base, "--").stdout[:SAIDA_MAX].decode("utf-8", "replace")

    def status(self, repo: str) -> str:
        self._seguro(repo)
        return self._rodar(repo, "status", "--porcelain=v1", "-z", "--untracked-files=normal").stdout.decode(
            "utf-8", "replace"
        )

    def branches(self, repo: str) -> tuple[str | None, list[str]]:
        self._seguro(repo)
        atual = self._rodar(repo, "branch", "--show-current").stdout.decode().strip() or None
        todas = self._rodar(repo, "for-each-ref", "--format=%(refname:short)", "refs/heads").stdout.decode()
        return atual, sorted(todas.split())[:200]

    def log(self, repo: str, limite: int) -> str:
        self._seguro(repo)
        n = str(max(1, min(limite, 200)))
        return self._rodar(repo, "log", "-n", n, "--no-color", "--format=%H%x00%ct%x00%an%x00%s").stdout.decode(
            "utf-8", "replace"
        )

    def blame(self, repo: str, caminho: str) -> str:
        self._seguro(repo)
        r = self._rodar(repo, "blame", "-c", "--date=short", "--", caminho)
        return r.stdout[:SAIDA_MAX].decode("utf-8", "replace")

    def worktrees(self, repo: str) -> str:
        self._seguro(repo)
        return self._rodar(repo, "worktree", "list", "--porcelain").stdout.decode("utf-8", "replace")

    def commit(self, repo: str, mensagem: str, autor: str, email: str) -> str:
        """Só o que está preparado. Sem hooks (ver ADR-29), sem push (R10). Autor = o Daniel."""
        self._seguro(repo)
        quem = ("-c", f"user.name={autor}", "-c", f"user.email={email}")  # o último -c vence
        self._rodar(repo, "commit", "--no-verify", "-F", "-", entrada=mensagem, forcado=(*_FORCADO, *quem))
        return self._rodar(repo, "rev-parse", "HEAD").stdout.decode().strip()

    def checkpoint(self, repo: str, ref: str, rotulo: str) -> str:
        """`stash create` faz um commit com o estado da worktree SEM mexer nela nem no índice.
        Worktree limpa: o checkpoint é o próprio HEAD."""
        self._seguro(repo)
        sha = self._rodar(repo, "stash", "create", rotulo[:80]).stdout.decode().strip()
        if not sha:
            sha = self._rodar(repo, "rev-parse", "--verify", "HEAD").stdout.decode().strip()
        self._rodar(repo, "update-ref", "-m", rotulo[:80], ref, sha)
        return sha

    def checkpoints(self, repo: str, prefixo: str) -> list[Checkpoint]:
        self._seguro(repo)
        formato = "--format=%(refname)%00%(objectname)%00%(creatordate:unix)%00%(subject)"
        r = self._rodar(repo, "for-each-ref", "--sort=-creatordate", formato, prefixo)
        saida: list[Checkpoint] = []
        for linha in r.stdout.decode("utf-8", "replace").splitlines():
            partes = linha.split("\0")
            if len(partes) == 4:
                ref, sha, quando, assunto = partes
                saida.append(Checkpoint(ref, sha, datetime.fromtimestamp(int(quando or 0), UTC), assunto))
        return saida

    def restaurar(self, repo: str, ref: str) -> None:
        """Volta os arquivos rastreados ao checkpoint. Quem chama faz um checkpoint ANTES (nada se perde)."""
        self._seguro(repo)
        sha = self._rodar(repo, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}").stdout.decode().strip()
        if not sha:
            raise ValidationFailedError("Checkpoint não encontrado.")
        self._rodar(repo, "restore", "--source", sha, "--worktree", "--", ".")
