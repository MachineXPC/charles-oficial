"""Caixa-preta (V3, NUC-09): grava cada linha da atividade (o que o agente fez, o que o Daniel mandou,
PARAR, pânico...) num registro encadeado por hash, com retenção por dias e por linhas.

Diferente da atividade da V2 (só na memória, 300 linhas), a caixa-preta sobrevive a reinício e dá
para exportar. Tudo passa por limpar_texto ANTES de gravar (R4): o que sai daqui nunca tem segredo."""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from datetime import timedelta

from ..domain.agentes import limpar_linha, limpar_texto
from ..domain.caixa_preta import TEXTO_MAX, Registro, Verificacao, verificar
from ..domain.log import FiltroLog
from ..domain.uso import ACAO, PEDIDO_PERMISSAO, UsoDia, uso_por_dia
from .ports import CaixaPretaRepository, Clock

log = logging.getLogger(__name__)

LOG_LINHA_MAX = 2000
PODAR_CADA = 500  # a retenção roda a cada N registros (e na partida), não num laço de fundo (R12)


class CaixaPretaService:
    def __init__(self, repo: CaixaPretaRepository, clock: Clock, dias: int = 30, linhas: int = 50_000) -> None:
        self._repo = repo
        self._clock = clock
        self._dias = dias
        self._linhas = linhas
        self._desde_poda = 0

    def registrar(self, agente: str, tipo: str, texto: str) -> Registro | None:
        """Nunca derruba quem chamou: se o disco falhar, o agente continua e o erro vai para o log."""
        try:
            limpo = limpar_texto(texto, TEXTO_MAX) or "—"
            r = self._repo.acrescentar(self._clock.now(), (agente or "charles")[:40], tipo[:40], limpo)
        except Exception:
            log.exception("caixa-preta: não consegui gravar")
            return None
        self._desde_poda += 1
        if self._desde_poda >= PODAR_CADA:
            self.podar()
        return r

    def podar(self) -> int:
        self._desde_poda = 0
        return self._repo.podar(self._clock.now() - timedelta(days=self._dias), self._linhas)

    def listar(self, limite: int = 100, agente: str | None = None, antes_de: int | None = None) -> list[Registro]:
        return self._repo.listar(limite, agente, antes_de)

    def log(self, f: FiltroLog) -> list[Registro]:
        """OFI-07: a caixa-preta filtrada. O texto passa de novo por limpar_linha (R4: pega o que foi
        gravado antes de uma regra nova de segredo)."""
        return [replace(r, texto=limpar_linha(r.texto, LOG_LINHA_MAX)) for r in self._repo.filtrar(f)]

    def uso(self, dias: int = 7) -> list[UsoDia]:
        """Ações e tempo ativo por agente e dia, contados dos eventos reais (NUC-14). Limitado pela
        retenção da caixa-preta: o que já foi podado não entra."""
        desde = self._clock.now() - timedelta(days=max(1, min(dias, 31)))
        return uso_por_dia(self._repo.eventos_desde(desde, (ACAO, PEDIDO_PERMISSAO, "acao_ok", "plano")))

    def verificar(self) -> Verificacao:
        return verificar(self._repo.todos())

    def exportar(self) -> str:
        """Uma linha JSON por registro (fácil de ler com `jq`), com os hashes para conferir fora."""
        return "".join(
            json.dumps(
                {
                    "id": r.id,
                    "em": r.em.isoformat(),
                    "agente": r.agente,
                    "tipo": r.tipo,
                    "texto": r.texto,
                    "hash_anterior": r.hash_anterior,
                    "hash": r.hash,
                },
                ensure_ascii=False,
            )
            + "\n"
            for r in self._repo.todos()
        )
