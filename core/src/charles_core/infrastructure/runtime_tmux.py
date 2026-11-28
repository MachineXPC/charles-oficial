"""Runtime real dos agentes: uma sessão tmux por agente, numa worktree própria (OFI-02/03/04).

Tudo roda com o MESMO prefixo de troca de usuário das verificações (`[agentes] executor_prefixo`,
ex.: `sudo -n -u agentes --`): a worktree é criada e o Claude Code roda como o usuário dos agentes,
nunca como o Core (ADR-30). Sem prefixo, este runtime não é usado (fica o SemRuntime).

Sessão: `charles-<agente>`. Interromper = tecla Esc na sessão; encerrar = Ctrl+C e, depois, fechar
a sessão (a worktree fica: nada é apagado). Os comandos são montados aqui e testados com um
executor falso; com tmux, sudo e Claude Code reais: NÃO VALIDADO."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable

from ..domain.errors import ConflictError
from ..domain.runtime import PedidoInicio, comando_claude

TIMEOUT = 20.0
Executar = Callable[[list[str]], tuple[int, str]]


def _executar(argv: list[str]) -> tuple[int, str]:
    try:
        r = subprocess.run(  # noqa: S603 - argv montado aqui, sem shell
            argv,
            capture_output=True,
            timeout=TIMEOUT,
            env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8"},
            check=False,
        )
    except subprocess.TimeoutExpired:
        return 124, "tempo esgotado"
    return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace")


def sessao(agente: str) -> str:
    return f"charles-{agente}"


class RuntimeTmux:
    def __init__(self, prefixo: list[str], claude: str = "claude", executar: Executar = _executar) -> None:
        self._prefixo = list(prefixo)
        self._claude = claude
        self._executar = executar

    @property
    def disponivel(self) -> bool:
        return bool(self._prefixo)

    def _rodar(self, *argv: str) -> tuple[int, str]:
        return self._executar([*self._prefixo, *argv])

    def iniciar(self, pedido: PedidoInicio, worktree: str) -> None:
        codigo, saida = self._rodar("git", "-C", pedido.repo, "worktree", "add", "-b", pedido.branch, worktree, "HEAD")
        if codigo != 0:
            ultima = (saida.strip().splitlines() or ["sem detalhe"])[-1][:200]
            raise ConflictError(f"Não deu para criar a worktree: {ultima}")
        if not self._abrir_sessao(pedido, worktree):
            raise ConflictError("Worktree criada, mas a sessão tmux não abriu. A worktree ficou (nada foi apagado).")

    def continuar(self, pedido: PedidoInicio, worktree: str) -> None:
        """Sessão nova na worktree que já existe (a missão sai do modo plan para a execução)."""
        if self._rodar("git", "-C", worktree, "rev-parse", "--is-inside-work-tree")[0] != 0:
            raise ConflictError(f"A worktree {worktree} não existe mais: nada para continuar.")
        if not self._abrir_sessao(pedido, worktree):
            raise ConflictError("A sessão tmux não abriu. A worktree ficou como estava.")

    def _abrir_sessao(self, pedido: PedidoInicio, worktree: str) -> bool:
        argv = ("tmux", "new-session", "-d", "-s", sessao(pedido.nome), "-c", worktree, "--")
        return self._rodar(*argv, *comando_claude(pedido, self._claude))[0] == 0

    def descartar(self, repo: str, branch: str, worktree: str, guardar_em: str) -> bool:
        """MIS-05: guarda o que existe (commits da branch e, se houver, as mudanças não commitadas)
        em refs/charles/... e só então remove a worktree e a branch. Nunca toca outra branch: quem
        chama só passa `agent/missao-<id>`. Arquivos NÃO rastreados não entram no `stash create`."""
        if not branch.startswith("agent/missao-") or not guardar_em.startswith("refs/charles/missoes/"):
            raise ConflictError("Só dá para descartar a branch de uma missão.")
        codigo, sha = self._rodar("git", "-C", worktree, "stash", "create", "missão revertida")
        if codigo == 0 and sha.strip():
            self._rodar("git", "-C", repo, "update-ref", f"{guardar_em}/wip", sha.strip())
        if self._rodar("git", "-C", repo, "update-ref", f"{guardar_em}/branch", f"refs/heads/{branch}")[0] != 0:
            return False  # sem guardar, não apaga nada
        self._rodar("git", "-C", repo, "worktree", "remove", "--force", worktree)
        return self._rodar("git", "-C", repo, "branch", "-D", branch)[0] == 0

    def interromper(self, agente: str) -> bool:
        return self._rodar("tmux", "send-keys", "-t", sessao(agente), "Escape")[0] == 0

    def encerrar(self, agente: str) -> bool:
        self._rodar("tmux", "send-keys", "-t", sessao(agente), "C-c")
        return self._rodar("tmux", "kill-session", "-t", sessao(agente))[0] == 0

    def enviar_texto(self, agente: str, texto: str) -> bool:
        # -l: o texto vai literal (nada de "C-c" ou nome de tecla escondido dentro dele).
        if self._rodar("tmux", "send-keys", "-t", sessao(agente), "-l", texto)[0] != 0:
            return False
        return self._rodar("tmux", "send-keys", "-t", sessao(agente), "Enter")[0] == 0

    def sessoes(self) -> list[str]:
        codigo, saida = self._rodar("tmux", "list-sessions", "-F", "#{session_name}")
        if codigo != 0:
            return []
        return sorted(s.removeprefix("charles-") for s in saida.split() if s.startswith("charles-"))
