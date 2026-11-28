"""Modo Foco (V3, MIS-18): silencia tudo, menos bloqueios e risco. Regra pura, uma tabela só.

Bloqueio = um agente parado esperando você (pedido de permissão ou pergunta): silenciar isso
deixaria o trabalho parado sem você saber. Risco = alerta crítico, evento de segurança (login novo,
falhas seguidas) e o pânico. O resto fica quieto: alerta de atenção/info segue a regra do horário
de silêncio (se ainda estiver ativo quando você sair do foco, chega nessa hora); os resumos
(diário da infra e dos agentes) daquele horário simplesmente não vão.

O foco só muda AVISOS. Nunca muda a política de risco (R2), a fila nem o PARAR."""

from __future__ import annotations

from enum import StrEnum


class TipoAviso(StrEnum):
    PEDIDO = "pedido"  # agente esperando você (bloqueio)
    PANICO = "panico"
    SEGURANCA = "seguranca"
    ALERTA_CRITICO = "alerta_critico"
    ALERTA = "alerta"  # atenção ou info
    RESUMO = "resumo"  # diário da infra e resumo dos agentes


PASSAM_NO_FOCO = frozenset({TipoAviso.PEDIDO, TipoAviso.PANICO, TipoAviso.SEGURANCA, TipoAviso.ALERTA_CRITICO})


def silenciado(tipo: TipoAviso, foco: bool) -> bool:
    return foco and tipo not in PASSAM_NO_FOCO
