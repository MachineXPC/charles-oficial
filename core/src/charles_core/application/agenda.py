"""Agendador mínimo (V3): roda tarefas internas do Charles em horários simples (domain/agenda.py).

Um laço leve de 30 s (R12: só compara horários; o trabalho só acontece na hora marcada). A última
execução de cada tarefa fica no banco, então reiniciar o Core não repete nem perde a do dia.
Tarefas aqui são do PRÓPRIO Charles (resumos; depois, criar missões recorrentes que ainda passam
pelo portão de plano). Nada de rodar comando arbitrário."""

from __future__ import annotations

import asyncio
import inspect
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, tzinfo

from ..domain.agenda import Horario, deve_rodar
from .ports import AgendaEstado, Clock

log = logging.getLogger(__name__)

INTERVALO = 30.0
Tarefa = Callable[[datetime], Awaitable[object] | object]  # o retorno é ignorado (só serve a testes)


@dataclass(frozen=True, slots=True)
class Agendada:
    nome: str
    horario: Horario
    tarefa: Tarefa


class Agenda:
    def __init__(self, estado: AgendaEstado, clock: Clock, fuso: tzinfo) -> None:
        self._estado = estado
        self._clock = clock
        self._fuso = fuso
        self._tarefas: dict[str, Agendada] = {}
        self._sempre: dict[str, Tarefa] = {}

    def adicionar(self, nome: str, horario: Horario, tarefa: Tarefa) -> None:
        self._tarefas[nome] = Agendada(nome, horario, tarefa)

    def a_cada_volta(self, nome: str, tarefa: Tarefa) -> None:
        """Tarefa chamada em toda volta (30 s) que guarda os próprios horários (ex.: recorrências de
        missão, que o Daniel cria e apaga com o Core rodando). Tem de ser barata quando não há nada."""
        self._sempre[nome] = tarefa

    def tarefas(self) -> list[Agendada]:
        return list(self._tarefas.values())

    @property
    def vazia(self) -> bool:
        return not self._tarefas and not self._sempre

    async def tick(self) -> list[str]:
        """Roda o que venceu. Devolve os nomes rodados (para teste e log)."""
        agora = self._clock.now()
        rodadas: list[str] = []
        for t in list(self._tarefas.values()):
            ultima = self._estado.ultima(t.nome)
            if ultima is None:
                # Primeira vez: marca agora e espera a próxima ocorrência (não dispara atrasado).
                self._estado.marcar(t.nome, agora)
                continue
            if not deve_rodar(t.horario, ultima, agora, self._fuso):
                continue
            self._estado.marcar(t.nome, agora)  # marca antes: um erro não vira repetição a cada 30 s
            try:
                resultado = t.tarefa(agora)
                if inspect.isawaitable(resultado):
                    await resultado
                rodadas.append(t.nome)
            except Exception:
                log.exception("agenda: a tarefa %s falhou", t.nome)
        for nome, tarefa in list(self._sempre.items()):
            try:
                resultado = tarefa(agora)
                if inspect.isawaitable(resultado):
                    await resultado
            except Exception:
                log.exception("agenda: a tarefa %s falhou", nome)
        return rodadas

    async def rodar_sempre(self) -> None:
        while True:
            await self.tick()
            await asyncio.sleep(INTERVALO)
