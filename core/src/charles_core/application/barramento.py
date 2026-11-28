"""Barramento de eventos em memória: avisa todas as janelas abertas (hub, satélites, kiosk) que
algo mudou, para que cada uma busque o estado novo no servidor.

Por que só o *nome* do que mudou ("decisoes", "agentes"...) e não os dados:
- o servidor continua sendo a única fonte da verdade (cada janela relê pela API, com as mesmas
  permissões de sempre — uma tela bloqueada não recebe nada que não poderia ler);
- vários avisos seguidos viram um só (o conjunto de pendências junta repetições), então um
  agente apressado não inunda o Pi nem o navegador.

O Core roda com 1 processo (ver ARCHITECTURE.md), então um barramento em memória basta."""

from __future__ import annotations

import asyncio
import contextlib
import threading
from collections.abc import AsyncIterator, Iterable

from ..domain.errors import ServiceUnavailableError

TOPICOS = frozenset(
    {"agentes", "decisoes", "atividade", "mensagens", "controle", "preferencias", "notas", "revisao", "missoes"}
)


class Assinatura:
    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self._pendentes: set[str] = set()
        self._sinal = asyncio.Event()

    def _marcar(self, topicos: Iterable[str]) -> None:  # roda no loop da assinatura
        self._pendentes.update(topicos)
        self._sinal.set()

    async def proximos(self, espera: float) -> set[str]:
        """Espera até `espera` segundos por novidades. Devolve vazio se nada mudou (hora do ping)."""
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._sinal.wait(), espera)
        self._sinal.clear()
        saida, self._pendentes = self._pendentes, set()
        return saida


class Barramento:
    def __init__(self, max_assinantes: int = 16) -> None:
        self.max_assinantes = max_assinantes
        self._assinaturas: set[Assinatura] = set()
        self._trava = threading.Lock()

    @property
    def assinantes(self) -> int:
        return len(self._assinaturas)

    def publicar(self, *topicos: str) -> None:
        """Pode ser chamado de qualquer thread (as rotas síncronas do FastAPI rodam num pool)."""
        with self._trava:
            alvos = list(self._assinaturas)
        for a in alvos:
            with contextlib.suppress(RuntimeError):  # loop já fechado (desligando)
                a._loop.call_soon_threadsafe(a._marcar, topicos)

    @contextlib.asynccontextmanager
    async def assinar(self) -> AsyncIterator[Assinatura]:
        assinatura = Assinatura(asyncio.get_running_loop())
        with self._trava:
            # Teto de conexões: cada janela aberta segura uma. Protege a RAM do Pi.
            if len(self._assinaturas) >= self.max_assinantes:
                raise ServiceUnavailableError("Janelas demais abertas ao mesmo tempo. Feche alguma e tente de novo.")
            self._assinaturas.add(assinatura)
        try:
            yield assinatura
        finally:
            with self._trava:
                self._assinaturas.discard(assinatura)
