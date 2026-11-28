"""Runtimes de agentes sem máquina real.

SemRuntime: o padrão hoje. O Charles não controla as sessões (o Daniel abre os agentes no terminal),
então só a pausa cooperativa (hook) funciona; interromper/encerrar à força devolvem False.

RuntimeFalso: para a demo e os testes. Lembra o que foi pedido e, na demo, avisa quem estiver
simulando os agentes (para o painel mostrar o agente parando de verdade)."""

from __future__ import annotations

from collections.abc import Callable


class SemRuntime:
    @property
    def disponivel(self) -> bool:
        return False

    def interromper(self, agente: str) -> bool:
        return False

    def encerrar(self, agente: str) -> bool:
        return False


class RuntimeFalso:
    def __init__(self, ao_encerrar: Callable[[str], None] | None = None) -> None:
        self.interrompidos: list[str] = []
        self.encerrados: list[str] = []
        self._ao_encerrar = ao_encerrar

    @property
    def disponivel(self) -> bool:
        return True

    def interromper(self, agente: str) -> bool:
        self.interrompidos.append(agente)
        return True

    def encerrar(self, agente: str) -> bool:
        self.encerrados.append(agente)
        if self._ao_encerrar is not None:
            self._ao_encerrar(agente)
        return True
