"""Runtimes de agentes sem máquina real.

SemRuntime: o padrão sem configuração. O Charles não controla as sessões (o Daniel abre os agentes
no terminal), então só a pausa cooperativa (hook) funciona; interromper/encerrar devolvem False e
iniciar pela Oficina é recusado com a explicação.

RuntimeFalso: para a demo e os testes. Lembra o que foi pedido e, na demo, avisa quem estiver
simulando os agentes (para o painel mostrar o agente parando ou aparecendo de verdade)."""

from __future__ import annotations

from collections.abc import Callable

from ..domain.errors import ValidationFailedError
from ..domain.runtime import PedidoInicio, comando_claude

SEM_RUNTIME = (
    "Sem runtime configurado: o Charles não inicia agentes. Configure [agentes] executor_prefixo e "
    "worktrees (veja docs/AGENTES.md) ou abra o agente no terminal."
)


class SemRuntime:
    @property
    def disponivel(self) -> bool:
        return False

    def interromper(self, agente: str) -> bool:
        return False

    def encerrar(self, agente: str) -> bool:
        return False

    def iniciar(self, pedido: PedidoInicio, worktree: str) -> None:
        raise ValidationFailedError(SEM_RUNTIME)

    def enviar_texto(self, agente: str, texto: str) -> bool:
        return False

    def sessoes(self) -> list[str]:
        return []

    def continuar(self, pedido: PedidoInicio, worktree: str) -> None:
        raise ValidationFailedError(SEM_RUNTIME)

    def descartar(self, repo: str, branch: str, worktree: str, guardar_em: str) -> bool:
        return False


class RuntimeFalso:
    def __init__(
        self,
        ao_encerrar: Callable[[str], None] | None = None,
        ao_iniciar: Callable[[PedidoInicio, str], None] | None = None,
    ) -> None:
        self.interrompidos: list[str] = []
        self.encerrados: list[str] = []
        self.iniciados: list[tuple[list[str], str]] = []  # (comando, worktree)
        self.textos: list[tuple[str, str]] = []
        self.continuados: list[tuple[list[str], str]] = []
        self.descartados: list[tuple[str, str, str, str]] = []  # (repo, branch, worktree, ref guardado)
        self._vivas: set[str] = set()
        self._ao_encerrar = ao_encerrar
        self._ao_iniciar = ao_iniciar

    @property
    def disponivel(self) -> bool:
        return True

    def interromper(self, agente: str) -> bool:
        self.interrompidos.append(agente)
        return True

    def encerrar(self, agente: str) -> bool:
        self.encerrados.append(agente)
        self._vivas.discard(agente)
        if self._ao_encerrar is not None:
            self._ao_encerrar(agente)
        return True

    def iniciar(self, pedido: PedidoInicio, worktree: str) -> None:
        if pedido.nome in self._vivas:
            raise ValidationFailedError(f"Já existe uma sessão '{pedido.nome}'.")
        self.iniciados.append((comando_claude(pedido), worktree))
        self._vivas.add(pedido.nome)
        if self._ao_iniciar is not None:
            self._ao_iniciar(pedido, worktree)

    def enviar_texto(self, agente: str, texto: str) -> bool:
        self.textos.append((agente, texto))
        return agente in self._vivas

    def sessoes(self) -> list[str]:
        return sorted(self._vivas)

    def continuar(self, pedido: PedidoInicio, worktree: str) -> None:
        if pedido.nome in self._vivas:
            raise ValidationFailedError(f"Já existe uma sessão '{pedido.nome}'.")
        self.continuados.append((comando_claude(pedido), worktree))
        self._vivas.add(pedido.nome)
        if self._ao_iniciar is not None:
            self._ao_iniciar(pedido, worktree)

    def descartar(self, repo: str, branch: str, worktree: str, guardar_em: str) -> bool:
        self.descartados.append((repo, branch, worktree, guardar_em))
        return True
