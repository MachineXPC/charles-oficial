"""Implementação em memória do armazenamento de aprovações de ferramenta.

Para demo e testes. Em produção, substituir por implementação persistente (SQLite).
"""

from __future__ import annotations

import threading
from datetime import datetime

from charles_core.domain.ferramentas import AprovacaoFerramenta, aprovar, usar_aprovacao


class AprovacaoFerramentaMemoria:
    """Armazenamento em memória para aprovações de ferramenta (demo/testes)."""

    def __init__(self) -> None:
        self._aprovacoes: dict[str, AprovacaoFerramenta] = {}
        self._lock = threading.Lock()

    def criar(self, aprovacao: AprovacaoFerramenta) -> None:
        with self._lock:
            self._aprovacoes[aprovacao.id] = aprovacao

    def obter(self, id: str) -> AprovacaoFerramenta | None:
        with self._lock:
            return self._aprovacoes.get(id)

    def aprovar(self, id: str, aprovador: str, agora: datetime) -> AprovacaoFerramenta | None:
        with self._lock:
            aprovacao = self._aprovacoes.get(id)
            if aprovacao is None:
                return None
            if aprovacao.expirada:
                return None
            if aprovacao.usada:
                return None
            if aprovacao.aprovadora is not None:
                return None

            nova = aprovar(aprovacao, aprovador, agora)
            self._aprovacoes[id] = nova
            return nova

    def usar(self, id: str, agora: datetime) -> AprovacaoFerramenta | None:
        with self._lock:
            aprovacao = self._aprovacoes.get(id)
            if aprovacao is None:
                return None
            if aprovacao.aprovadora is None:
                return None
            if aprovacao.usada:
                return None
            if aprovacao.expirada:
                return None

            nova = usar_aprovacao(aprovacao, agora)
            self._aprovacoes[id] = nova
            return nova

    def limpar_expiradas(self, agora: datetime) -> int:
        with self._lock:
            expiradas = [id for id, a in self._aprovacoes.items() if a.expirada]
            for id in expiradas:
                del self._aprovacoes[id]
            return len(expiradas)
