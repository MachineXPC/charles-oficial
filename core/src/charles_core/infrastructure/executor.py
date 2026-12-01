"""Executores das verificações da Cabine (CAB-05).

`ExecutorComPrefixo` é o real: roda `prefixo + argv` na worktree. O prefixo é OBRIGATÓRIO e deve
trocar de usuário (ex.: `sudo -n -u agentes --`): o código da worktree é do agente, e rodá-lo com o
usuário do Core daria ao agente os segredos e o banco do Core. Sem prefixo, fica indisponível —
nunca cai para "rodar como o Core". Grupo de processos próprio: no tempo limite, mata os filhos
também (um teste que abre servidor não fica para trás). Testado com comandos locais; com o sudo e o
usuário `agentes` reais: NÃO VALIDADO."""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import time

from ..application.ports import Execucao

SAIDA_MAX = 1_000_000


class ExecutorComPrefixo:
    def __init__(self, prefixo: list[str]) -> None:
        self._prefixo = list(prefixo)

    @property
    def disponivel(self) -> bool:
        return bool(self._prefixo)

    def rodar(self, repo: str, argv: list[str], timeout: float) -> Execucao:
        if not self._prefixo:
            raise RuntimeError("executor sem prefixo de troca de usuário")
        inicio = time.monotonic()
        proc = subprocess.Popen(  # noqa: S603 - argv fixo do core.toml, sem shell
            [*self._prefixo, *argv],
            cwd=repo,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8", "CI": "1"},
            start_new_session=True,
        )
        try:
            saida, _ = proc.communicate(timeout=timeout)
            codigo: int | None = proc.returncode
        except subprocess.TimeoutExpired:
            _matar_grupo(proc)
            saida, _ = proc.communicate()
            codigo = None
        cortada = len(saida) > SAIDA_MAX
        return Execucao(codigo, saida[-SAIDA_MAX:], cortada, time.monotonic() - inicio)


def _matar_grupo(proc: subprocess.Popen[bytes]) -> None:
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=3)
    except (ProcessLookupError, subprocess.TimeoutExpired):
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)


class ExecutorDemo:
    """Saídas fixas: 'testes' passa, 'lint' acha um problema, o resto passa."""

    disponivel = True

    def rodar(self, repo: str, argv: list[str], timeout: float) -> Execucao:
        if "lint" in argv or "ruff" in argv:
            saida = b"core/api/agentes.py:13:5: F841 variavel 'x' nao usada\nFound 1 error.\n"
            return Execucao(1, saida, False, 0.4)
        saida = b"........................ [100%]\n24 passed in 1.21s\n"
        return Execucao(0, saida, False, 1.2)
