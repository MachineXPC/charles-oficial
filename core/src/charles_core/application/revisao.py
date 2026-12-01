"""Revisão na Cabine (V3, CAB-01, CAB-02, CAB-06): diff do agente, rejeitar/aceitar por trecho,
comentar um trecho e checkpoints.

Regras que este arquivo garante:
- só mexe em worktree DENTRO das raízes configuradas (`[agentes] raizes_git`); o caminho vem do
  hook, ou seja, do agente, então nunca é confiável sozinho;
- antes de alterar a worktree (rejeitar, restaurar) grava um checkpoint: nada se perde;
- durante a alteração o agente fica pausado (pausa temporária do ControleService);
- o diff mostrado passa por limpar_texto (R4); o id de cada trecho é calculado no texto ORIGINAL,
  para o patch aplicado ser exatamente o que o git produziu;
- "aceitar" um trecho é só uma marca de revisão (não faz stage, commit nem nada no git: R10)."""

from __future__ import annotations

import threading
from dataclasses import replace
from pathlib import Path

from ..domain.agentes import TipoEvento, limpar_linha, limpar_texto, validar_nome
from ..domain.errors import ConflictError, NotFoundError, PermissionDeniedError, ValidationFailedError
from ..domain.git import REF_CHECKPOINT, ArquivoDiff, Diff, Trecho, ler_diff, patch_de_um_trecho, ref_checkpoint
from ..domain.pedidos_cabine import Pedido, montar_pedido
from .agentes import AgentesService
from .barramento import Barramento
from .controle import ControleService
from .ports import AuditLog, Checkpoint, Clock, GitPort

LINHA_MAX = 2000
COMENTARIO_MAX = 2000
TRECHO_NO_COMENTARIO = 40  # linhas do trecho que vão junto com o comentário
ACEITOS_MAX = 2000


class RevisaoService:
    def __init__(
        self,
        git: GitPort,
        agentes: AgentesService,
        controle: ControleService,
        clock: Clock,
        barramento: Barramento,
        auditoria: AuditLog,
        raizes: tuple[Path, ...],
    ) -> None:
        self._git = git
        self._agentes = agentes
        self._controle = controle
        self._clock = clock
        self._barramento = barramento
        self._auditoria = auditoria
        self._raizes = tuple(r.resolve() for r in raizes)
        # Marcas de "aceito" por agente. Em memória de propósito: são só uma ajuda visual; o id do
        # trecho muda se o conteúdo mudar, então uma marca nunca vale para outra versão do trecho.
        self._aceitos: dict[str, set[str]] = {}
        self._trava = threading.Lock()

    @property
    def git(self) -> GitPort:
        """O mesmo adaptador para a Oficina (na demo, o mesmo estado em memória)."""
        return self._git

    @property
    def ligado(self) -> bool:
        return bool(self._raizes)

    # ------------------------------------------------------------ leitura
    def diff(self, agente: str) -> tuple[Diff, frozenset[str]]:
        nome, repo = self._repo(agente)
        bruto = ler_diff(self._git.diff(repo))
        with self._trava:
            aceitos = frozenset(self._aceitos.get(nome, set()))
        return sanitizar_diff(bruto), aceitos

    def worktree(self, agente: str) -> str:
        """Caminho real da worktree do agente, só se estiver dentro das raízes (para outros leitores)."""
        return self._repo(agente)[1]

    def checkpoints(self, agente: str) -> list[Checkpoint]:
        nome, repo = self._repo(agente)
        return self._git.checkpoints(repo, f"{REF_CHECKPOINT}/{nome}")

    # ------------------------------------------------------------ ações do Daniel
    def rejeitar(self, agente: str, trecho_id: str, quem: str) -> Checkpoint:
        """Desfaz UM trecho na worktree do agente. Devolve o checkpoint gravado antes."""
        nome, repo = self._repo(agente)
        with self._controle.pausa_temporaria(nome, quem, "Cabine: rejeitando um trecho"):
            arquivo, trecho = self._achar(repo, trecho_id)
            cp = self._gravar_checkpoint(nome, repo, f"antes de rejeitar {arquivo.caminho}")
            self._git.aplicar(repo, patch_de_um_trecho(arquivo, trecho), reverso=True)
        with self._trava:
            self._aceitos.get(nome, set()).discard(trecho_id)
        self._registrar("revisao_rejeitar", f"{quem} rejeitou um trecho de {arquivo.caminho} em {nome}", nome)
        return cp

    def aceitar(self, agente: str, trecho_id: str, quem: str) -> None:
        nome, repo = self._repo(agente)
        arquivo, _ = self._achar(repo, trecho_id)
        with self._trava:
            marcas = self._aceitos.setdefault(nome, set())
            if len(marcas) >= ACEITOS_MAX:
                marcas.clear()
            marcas.add(trecho_id)
        self._registrar("revisao_aceitar", f"{quem} aceitou um trecho de {arquivo.caminho} em {nome}", nome)

    def comentar(self, agente: str, trecho_id: str, texto: str, quem: str) -> None:
        """O comentário vira mensagem ao agente (CAB-02), com arquivo:linha e o próprio trecho."""
        nome, repo = self._repo(agente)
        limpo = limpar_texto(texto, COMENTARIO_MAX)
        if not limpo or not limpo.strip():
            raise ValidationFailedError("O comentário está vazio.")
        arquivo, trecho = self._achar(repo, trecho_id)
        onde = f"{arquivo.caminho}:{trecho.inicio_novo}"
        corpo = f"Comentário do Daniel em {onde}\n{limpo}\n\n" + _contexto(trecho)
        self._agentes.enviar_mensagem(nome, corpo, quem)

    def pedir(self, agente: str, pedido: Pedido, texto: str | None, trecho_id: str | None, quem: str) -> None:
        """Pedidos prontos (por que, duas alternativas, pergunta lateral, mensagem de commit, aula):
        modelo fixo + texto do Daniel + (opcional) o trecho do diff como contexto."""
        if trecho_id is not None:
            nome, repo = self._repo(agente)
            arquivo, trecho = self._achar(repo, trecho_id)
            contexto: str | None = f"Sobre {arquivo.caminho}:{trecho.inicio_novo}\n" + _contexto(trecho)
        else:
            nome, contexto = validar_nome(agente), None
        self._agentes.enviar_mensagem(nome, montar_pedido(pedido, texto, contexto), quem)
        self._registrar("cabine_pedido", f"{quem} pediu '{pedido.value}' a {nome}", nome)

    def criar_checkpoint(self, agente: str, quem: str, rotulo: str | None = None) -> Checkpoint:
        nome, repo = self._repo(agente)
        texto = limpar_texto(rotulo, 80, uma_linha=True) or "checkpoint do Daniel"
        cp = self._gravar_checkpoint(nome, repo, texto)
        self._registrar("revisao_checkpoint", f"{quem} gravou checkpoint {cp.ref.rsplit('/', 1)[-1]} de {nome}", nome)
        return cp

    def restaurar(self, agente: str, numero: int, quem: str) -> Checkpoint:
        """Volta a worktree ao checkpoint `numero`. Grava antes um checkpoint do estado atual."""
        nome, repo = self._repo(agente)
        ref = ref_checkpoint(nome, numero)
        if all(c.ref != ref for c in self._git.checkpoints(repo, f"{REF_CHECKPOINT}/{nome}")):
            raise NotFoundError("Checkpoint não encontrado.")
        with self._controle.pausa_temporaria(nome, quem, "Cabine: restaurando um checkpoint"):
            antes = self._gravar_checkpoint(nome, repo, f"antes de restaurar {numero}")
            self._git.restaurar(repo, ref)
        self._registrar("revisao_restaurar", f"{quem} restaurou {nome} ao checkpoint {numero}", nome)
        return antes

    # ------------------------------------------------------------ apoio
    def localizar(self, agente: str) -> tuple[str, str]:
        """(nome, worktree real) já conferidos contra as raízes. Outros casos de uso que rodam algo
        na worktree (verificações da Cabine) passam por aqui: uma regra só de onde o Core entra."""
        return self._repo(agente)

    def _repo(self, agente: str) -> tuple[str, str]:
        if not self._raizes:
            raise ValidationFailedError("Git da Cabine desligado: configure [agentes] raizes_git no core.toml.")
        nome = validar_nome(agente)
        a = self._agentes.agente(nome)
        if a is None:
            raise NotFoundError(f"Agente '{nome}' não encontrado.")
        if not a.worktree:
            raise ValidationFailedError("Este agente não informou uma worktree.")
        real = Path(a.worktree).resolve()  # segue links: o destino é que precisa estar na raiz
        if not any(real == r or real.is_relative_to(r) for r in self._raizes):
            raise PermissionDeniedError("A worktree deste agente está fora das raízes permitidas.")
        return nome, str(real)

    def _achar(self, repo: str, trecho_id: str) -> tuple[ArquivoDiff, Trecho]:
        achado = ler_diff(self._git.diff(repo)).trecho(trecho_id)
        if achado is None:
            raise ConflictError("Esse trecho mudou ou não existe mais. Recarregue o diff.")
        return achado

    def _gravar_checkpoint(self, nome: str, repo: str, rotulo: str) -> Checkpoint:
        existentes = self._git.checkpoints(repo, f"{REF_CHECKPOINT}/{nome}")
        numeros = [int(n) for c in existentes if (n := c.ref.rsplit("/", 1)[-1]).isdigit()]
        ref = ref_checkpoint(nome, max(numeros, default=0) + 1)
        sha = self._git.checkpoint(repo, ref, rotulo)
        return Checkpoint(ref, sha, self._clock.now(), rotulo)

    def _registrar(self, evento: str, texto: str, agente: str) -> None:
        self._auditoria.record(evento, self._clock.now(), None, texto[:300])
        self._agentes.anotar(agente, TipoEvento.AVISO, texto)
        self._barramento.publicar("revisao", "atividade")


def _contexto(trecho: Trecho) -> str:
    linhas = list(trecho.linhas[:TRECHO_NO_COMENTARIO])
    if len(trecho.linhas) > TRECHO_NO_COMENTARIO:
        linhas.append("…")
    return f"Trecho:\n```diff\n{trecho.cabecalho}\n" + "\n".join(linhas) + "\n```"


def sanitizar_diff(d: Diff) -> Diff:
    """O diff para a TELA (R4). Os ids dos trechos vêm do texto original e não mudam aqui."""

    def linha(t: str) -> str:
        return limpar_linha(t, LINHA_MAX)

    return replace(
        d,
        arquivos=tuple(
            replace(
                a,
                caminho=limpar_texto(a.caminho, 300, uma_linha=True) or "",
                cabecalho=tuple(linha(c) for c in a.cabecalho),
                trechos=tuple(
                    replace(t, cabecalho=linha(t.cabecalho), linhas=tuple(linha(x) for x in t.linhas))
                    for t in a.trechos
                ),
            )
            for a in d.arquivos
        ),
    )
