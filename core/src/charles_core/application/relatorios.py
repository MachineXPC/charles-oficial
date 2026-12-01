"""Resumo dos agentes (V3, NUC-17 e NUC-32): junta fatos de outros casos de uso (só leitura)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

from ..domain.agentes import StatusDecisao
from ..domain.notas import EstadoNota
from ..domain.relatorios import FatosAgentes, UsoAgente
from .agentes import AgentesService
from .caixa_preta import CaixaPretaService
from .notas import NotasService
from .ports import Clock

DECISOES_LIDAS = 1000  # teto da leitura: um resumo nunca varre o banco inteiro


class RelatoriosService:
    def __init__(
        self,
        agentes: AgentesService,
        caixa_preta: CaixaPretaService,
        notas: NotasService,
        clock: Clock,
        linha_missoes: Callable[[datetime], str | None] | None = None,
    ) -> None:
        self._agentes = agentes
        self._caixa_preta = caixa_preta
        self._notas = notas
        self._clock = clock
        self._linha_missoes = linha_missoes

    def fatos(self, dias: int = 1) -> FatosAgentes:
        dias = max(1, min(dias, 31))
        ate = self._clock.now()
        desde = ate - timedelta(days=dias)
        resolvidas = [d for d in self._agentes.resolvidas(DECISOES_LIDAS) if d.criada_em >= desde]
        pendentes = self._agentes.pendentes()

        def conta(status: StatusDecisao, prefixo: str | None, inverso: bool = False) -> int:
            def casa(por: str | None) -> bool:
                tem = prefixo is not None and (por or "").startswith(prefixo)
                return not tem if inverso else tem

            return sum(1 for d in resolvidas if d.status is status and casa(d.resolvida_por))

        uso: dict[str, UsoAgente] = {}
        for u in self._caixa_preta.uso(dias):
            if u.dia < desde.date():
                continue
            atual = uso.get(u.agente, UsoAgente(u.agente, 0, 0.0))
            uso[u.agente] = UsoAgente(u.agente, atual.acoes + u.acoes, atual.minutos + u.ativo.total_seconds() / 60)
        return FatosAgentes(
            desde=desde,
            ate=ate,
            dias=dias,
            pedidos=len(resolvidas) + sum(1 for d in pendentes if d.criada_em >= desde),
            aprovadas_por_voce=conta(StatusDecisao.APROVADA, "modo ", inverso=True),
            negadas_por_voce=conta(StatusDecisao.NEGADA, "regra #", inverso=True),
            negadas_por_regra=conta(StatusDecisao.NEGADA, "regra #"),
            aprovadas_pelo_modo=conta(StatusDecisao.APROVADA, "modo "),
            expiradas=sum(1 for d in resolvidas if d.status is StatusDecisao.EXPIRADA),
            esperando_agora=len(pendentes),
            sugestoes_de_nota=len(self._notas.listar(estado=EstadoNota.SUGERIDA, limite=200)),
            uso=tuple(sorted(uso.values(), key=lambda u: u.agente)),
            missoes=self._linha_missoes(desde) if self._linha_missoes else None,
        )
