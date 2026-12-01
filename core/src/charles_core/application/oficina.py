"""Oficina (V3, OFI-03, OFI-04, NUC-08, NUC-15, NUC-27): o Daniel inicia, assume e devolve agentes.

- Iniciar: só de um repositório da lista fechada do core.toml, numa worktree NOVA dentro das raízes
  (`[agentes] worktrees/<nome>`), com prompt de modelo fixo (domain/runtime.py). Recusa de verdade
  além do limite de simultâneos (o que a etapa 2f prometeu para quando houvesse runtime).
- Assumir: pausa o agente, interrompe a ação em andamento e diz como entrar na sessão dele.
  Devolver: retoma. Os pedidos de permissão do agente continuam indo para a fila (nada muda no hook).
- Enviar texto: digita na sessão do agente, como se fosse o Daniel no terminal (sanitizado).
Nada aqui decide risco (R2): o agente iniciado continua sob o hook e a política de sempre."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, tzinfo
from pathlib import Path

from ..domain.agentes import TipoEvento, limpar_texto, validar_nome
from ..domain.errors import ConflictError, NotFoundError, ValidationFailedError
from ..domain.missoes import dentro_do_horario
from ..domain.runtime import PedidoInicio, validar_pedido
from ..domain.uso import acima_do_limite
from .agentes import AgentesService
from .barramento import Barramento
from .controle import ControleService
from .ports import AuditLog, Clock, RuntimeAgentes

TEXTO_MAX = 2000
SEM_CONFIG = "Oficina sem repositórios/worktrees configurados ([agentes] repositorios e worktrees no core.toml)."


def _hhmm(minutos: int) -> str:
    return f"{minutos // 60:02d}:{minutos % 60:02d}"


@dataclass(frozen=True, slots=True)
class Inicio:
    pedido: PedidoInicio
    worktree: str


class OficinaService:
    def __init__(
        self,
        runtime: RuntimeAgentes,
        agentes: AgentesService,
        controle: ControleService,
        clock: Clock,
        barramento: Barramento,
        auditoria: AuditLog,
        repositorios: tuple[Path, ...],
        worktrees: Path | None,
        modelos: tuple[str, ...],
        travar: Callable[[str, str, str], object] | None = None,
        *,
        janela: tuple[int, int] | None = None,
        fuso: tzinfo = UTC,
    ) -> None:
        self._travar = travar
        self._janela = janela
        self._fuso = fuso
        self._runtime = runtime
        self._agentes = agentes
        self._controle = controle
        self._clock = clock
        self._barramento = barramento
        self._auditoria = auditoria
        self._repositorios = repositorios
        self._worktrees = worktrees
        self._modelos = modelos

    @property
    def disponivel(self) -> bool:
        return self._runtime.disponivel and bool(self._repositorios) and self._worktrees is not None

    def repositorios(self) -> list[str]:
        return [str(r) for r in self._repositorios]

    def modelos(self) -> list[str]:
        return list(self._modelos)

    def sessoes(self) -> list[str]:
        return self._runtime.sessoes()

    @property
    def janela(self) -> str | None:
        return f"{_hhmm(self._janela[0])}-{_hhmm(self._janela[1])}" if self._janela else None

    def conferir_janela(self) -> None:
        """MIS-17: agente só COMEÇA dentro da janela de execução (hora local de [home] timezone). Quem
        já está rodando não é parado: parar é decisão sua (PARAR), não do relógio."""
        if not dentro_do_horario(self._janela, self._clock.now().astimezone(self._fuso)):
            raise ConflictError(
                f"Fora da janela de execução ({self.janela}, [agentes] janela_execucao): nada foi iniciado."
            )

    def iniciar(
        self,
        nome: str,
        repositorio: str,
        tarefa: str,
        quem: str,
        *,
        escopo: list[str] | None = None,
        travados: list[str] | None = None,
        modelo: str | None = None,
        ensaio: bool = False,
    ) -> Inicio:
        pedido, repo, worktree = self._preparar(nome, repositorio, tarefa, escopo, travados, modelo, ensaio)
        if worktree.exists():
            raise ConflictError(f"A pasta {worktree} já existe: escolha outro nome (nada é sobrescrito).")
        self._runtime.iniciar(pedido, str(worktree))
        if self._travar is not None:
            for caminho in pedido.travados:  # além do aviso no prompt, a regra que nega e o alerta no diff
                self._travar(pedido.nome, caminho, quem)
        tipo = "ensaio (só planeja)" if pedido.ensaio else "agente"
        self._auditoria.record(
            "oficina_iniciar", self._clock.now(), None, f"{quem} iniciou {tipo} {pedido.nome} em {repo.name}"[:300]
        )
        self._barramento.publicar("agentes", "atividade")
        return Inicio(pedido, str(worktree))

    def continuar(
        self,
        nome: str,
        repositorio: str,
        tarefa: str,
        quem: str,
        *,
        escopo: list[str] | None = None,
        modelo: str | None = None,
        ensaio: bool = False,
    ) -> Inicio:
        """Sessão nova na worktree do agente, que já existe (Missão: do plano para a execução). A
        sessão anterior precisa ter sido encerrada antes; as travas já estão no lugar."""
        pedido, repo, worktree = self._preparar(nome, repositorio, tarefa, escopo, None, modelo, ensaio)
        self._runtime.continuar(pedido, str(worktree))
        self._auditoria.record(
            "oficina_continuar", self._clock.now(), None, f"{quem} continuou {pedido.nome} em {repo.name}"[:300]
        )
        self._barramento.publicar("agentes", "atividade")
        return Inicio(pedido, str(worktree))

    def worktree_de(self, nome: str) -> str | None:
        return str(self._worktrees / validar_nome(nome)) if self._worktrees is not None else None

    def _preparar(
        self,
        nome: str,
        repositorio: str,
        tarefa: str,
        escopo: list[str] | None,
        travados: list[str] | None,
        modelo: str | None,
        ensaio: bool,
    ) -> tuple[PedidoInicio, Path, Path]:
        if not self._runtime.disponivel:
            raise ValidationFailedError("Sem runtime: configure [agentes] executor_prefixo (ADR-30).")
        if not self._repositorios or self._worktrees is None:
            raise ValidationFailedError(SEM_CONFIG)
        self.conferir_janela()
        repo = next((r for r in self._repositorios if str(r) == repositorio), None)
        if repo is None:
            raise ValidationFailedError("Repositório fora da lista do core.toml.")
        pedido = validar_pedido(nome, str(repo), tarefa, escopo or [], travados or [], modelo, ensaio, self._modelos)
        limite = self._agentes.limite
        if limite is not None and acima_do_limite(self._agentes.ativos(exceto=pedido.nome), limite):
            raise ConflictError(f"Limite de {limite} agentes simultâneos. Encerre um antes de iniciar outro.")
        if pedido.nome in self._runtime.sessoes():
            raise ConflictError(f"Já existe uma sessão '{pedido.nome}'.")
        return pedido, repo, self._worktrees / pedido.nome

    def assumir(self, agente: str, quem: str) -> str:
        """Pausa + interrompe. Devolve o comando para entrar na sessão (terminal do Daniel)."""
        nome = self._existente(agente)
        self._controle.parar(nome, quem, "Oficina: o Daniel assumiu o controle")
        self._registrar("oficina_assumir", f"{quem} assumiu o controle de {nome}", nome)
        return f"tmux attach -t charles-{nome}"

    def devolver(self, agente: str, quem: str) -> None:
        nome = self._existente(agente)
        self._controle.retomar(nome, quem)
        self._registrar("oficina_devolver", f"{quem} devolveu o controle a {nome}", nome)

    def enviar(self, agente: str, texto: str, quem: str) -> bool:
        nome = self._existente(agente)
        limpo = limpar_texto(texto, TEXTO_MAX, uma_linha=True)
        if not limpo:
            raise ValidationFailedError("O texto está vazio.")
        ok = self._runtime.enviar_texto(nome, limpo)
        self._registrar("oficina_enviar", f"{quem} digitou na sessão de {nome}" + ("" if ok else " (sem sessão)"), nome)
        return ok

    def interromper(self, agente: str) -> bool:
        """Envia Esc para a sessão do agente (interrompe ação em andamento)."""
        nome = self._existente(agente)
        return self._runtime.interromper(nome)

    def _existente(self, agente: str) -> str:
        nome = validar_nome(agente)
        if self._agentes.agente(nome) is None:
            raise NotFoundError(f"Agente '{nome}' não encontrado.")
        return nome

    def _registrar(self, evento: str, texto: str, agente: str) -> None:
        self._auditoria.record(evento, self._clock.now(), None, texto[:300])
        self._agentes.anotar(agente, TipoEvento.AVISO, texto)
        self._barramento.publicar("agentes", "atividade", "controle")
