"""Git completo da Oficina (V3, OFI-08), na worktree de um agente.

Ler: status, o que está e o que não está preparado (por trecho), branches, log, blame, worktrees.
Mudar: preparar/despreparar UM trecho (só o índice) e commit — só por ação do Daniel, com a
mensagem dele e o autor do core.toml; nunca push, merge ou troca de branch (R10). Durante as
mudanças o agente fica pausado. A worktree passa pela mesma conferência de raízes da Cabine."""

from __future__ import annotations

from dataclasses import dataclass

from ..domain.agentes import TipoEvento, limpar_linha
from ..domain.errors import ConflictError
from ..domain.git import (
    ArquivoStatus,
    Commit,
    Diff,
    Worktree,
    ler_diff,
    ler_log,
    ler_status,
    ler_worktrees,
    patch_de_um_trecho,
    validar_caminho_relativo,
    validar_commit,
)
from .agentes import AgentesService
from .barramento import Barramento
from .controle import ControleService
from .ports import AuditLog, Clock, GitPort
from .revisao import RevisaoService, sanitizar_diff

BLAME_LINHAS = 2000


@dataclass(frozen=True, slots=True)
class EstadoGit:
    branch: str | None
    branches: tuple[str, ...]
    arquivos: tuple[ArquivoStatus, ...]
    preparado: Diff
    nao_preparado: Diff


class GitOficinaService:
    def __init__(
        self,
        git: GitPort,
        revisao: RevisaoService,
        agentes: AgentesService,
        controle: ControleService,
        clock: Clock,
        barramento: Barramento,
        auditoria: AuditLog,
        autor: str,
        email: str,
    ) -> None:
        self._git = git
        self._revisao = revisao
        self._agentes = agentes
        self._controle = controle
        self._clock = clock
        self._barramento = barramento
        self._auditoria = auditoria
        self._autor = autor
        self._email = email

    def estado(self, agente: str) -> EstadoGit:
        _, repo = self._revisao.localizar(agente)
        atual, todas = self._git.branches(repo)
        return EstadoGit(
            atual,
            tuple(todas),
            tuple(ler_status(self._git.status(repo))),
            sanitizar_diff(ler_diff(self._git.diff_stage(repo, preparado=True))),
            sanitizar_diff(ler_diff(self._git.diff_stage(repo, preparado=False))),
        )

    def log(self, agente: str, limite: int = 50) -> list[Commit]:
        _, repo = self._revisao.localizar(agente)
        return ler_log(self._git.log(repo, limite))

    def blame(self, agente: str, caminho: str) -> list[str]:
        _, repo = self._revisao.localizar(agente)
        linhas = self._git.blame(repo, validar_caminho_relativo(caminho)).splitlines()
        return [limpar_linha(x, 500) for x in linhas[:BLAME_LINHAS]]

    def worktrees(self, agente: str) -> list[Worktree]:
        _, repo = self._revisao.localizar(agente)
        return ler_worktrees(self._git.worktrees(repo))

    def preparar(self, agente: str, trecho_id: str, quem: str, *, desfazer: bool = False) -> None:
        """Stage (ou unstage, com desfazer) de UM trecho. Só mexe no índice."""
        nome, repo = self._revisao.localizar(agente)
        with self._controle.pausa_temporaria(nome, quem, "Oficina: preparando um trecho"):
            achado = ler_diff(self._git.diff_stage(repo, preparado=desfazer)).trecho(trecho_id)
            if achado is None:
                raise ConflictError("Esse trecho mudou ou não existe mais. Recarregue.")
            arquivo, trecho = achado
            self._git.aplicar(repo, patch_de_um_trecho(arquivo, trecho), reverso=desfazer, indice=True)
        verbo = "tirou do stage" if desfazer else "preparou"
        self._registrar("git_stage", f"{quem} {verbo} um trecho de {arquivo.caminho} em {nome}", nome)

    def commit(self, agente: str, mensagem: str, quem: str) -> str:
        nome, repo = self._revisao.localizar(agente)
        msg = validar_commit(mensagem, self._autor, self._email)
        with self._controle.pausa_temporaria(nome, quem, "Oficina: commit do Daniel"):
            sha = self._git.commit(repo, msg, self._autor, self._email)
        self._registrar("git_commit", f"{quem} fez commit {sha[:10]} em {nome}: {msg.splitlines()[0][:80]}", nome)
        return sha

    def _registrar(self, evento: str, texto: str, agente: str) -> None:
        self._auditoria.record(evento, self._clock.now(), None, texto[:300])
        self._agentes.anotar(agente, TipoEvento.AVISO, texto)
        self._barramento.publicar("revisao", "atividade")
