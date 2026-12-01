"""Uso, orçamento e limite de agentes (V3, NUC-14 e NUC-15): regras puras.

Só dados REAIS: ações e tempo ativo saem dos eventos que o hook relatou (a caixa-preta). Tokens e
custo não vêm nos hooks do Claude Code, então aparecem como "n/d" — nunca estimados."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import pairwise

# Entre dois eventos com mais que isso de intervalo, o agente estava parado (esperando você,
# ocioso...): o intervalo não conta como tempo ativo.
PAUSA_LONGA = timedelta(minutes=5)
# Tipos da caixa-preta que contam (valores de TipoEvento).
ACAO = "acao"
PEDIDO_PERMISSAO = "permissao"


@dataclass(frozen=True, slots=True)
class EventoUso:
    agente: str
    em: datetime
    tipo: str


@dataclass(frozen=True, slots=True)
class UsoDia:
    agente: str
    dia: date  # dia em UTC (o banco guarda UTC)
    acoes: int
    permissoes: int
    ativo: timedelta
    tokens: None = None  # sem fonte real nos hooks: sempre "n/d"


def uso_por_dia(eventos: Iterable[EventoUso]) -> list[UsoDia]:
    """Agrupa por agente e dia. Tempo ativo = soma dos intervalos curtos entre eventos seguidos."""
    grupos: dict[tuple[str, date], list[EventoUso]] = {}
    for e in eventos:
        grupos.setdefault((e.agente, e.em.date()), []).append(e)
    saida: list[UsoDia] = []
    for (agente, dia), lista in grupos.items():
        lista.sort(key=lambda e: e.em)
        ativo = sum(
            (b.em - a.em for a, b in pairwise(lista) if b.em - a.em <= PAUSA_LONGA),
            timedelta(),
        )
        saida.append(
            UsoDia(
                agente,
                dia,
                sum(e.tipo == ACAO for e in lista),
                sum(e.tipo == PEDIDO_PERMISSAO for e in lista),
                ativo,
            )
        )
    saida.sort(key=lambda u: (u.dia, u.agente), reverse=True)
    return saida


@dataclass(frozen=True, slots=True)
class Orcamento:
    """Limite de uma missão ou agente. None = sem limite naquele eixo."""

    max_acoes: int | None = None
    max_minutos: int | None = None


def estourou(acoes: int, ativo: timedelta, orc: Orcamento) -> str | None:
    """Motivo do estouro (para pausar e avisar), ou None. Pausar é sempre o lado seguro."""
    if orc.max_acoes is not None and acoes >= orc.max_acoes:
        return f"orçamento de {orc.max_acoes} ações esgotado"
    if orc.max_minutos is not None and ativo >= timedelta(minutes=orc.max_minutos):
        return f"orçamento de {orc.max_minutos} min de trabalho esgotado"
    return None


# ------------------------------------------------------------------ limite de agentes
def acima_do_limite(ativos_outros: int, limite: int) -> bool:
    """Um agente novo passa do limite se os OUTROS ativos já ocupam todas as vagas."""
    return ativos_outros >= limite


def sugerir_limite(ram_total_mb: int | None, por_agente_mb: int = 700, reserva_mb: int = 2560) -> int | None:
    """Sugestão a partir da RAM MEDIDA da máquina: reserva para o sistema, o Core e o editor, e
    ~700 MB por agente (o Claude Code mais o que ele roda: testes, build). É ponto de partida, não
    verdade: meça o RSS real com os seus projetos e ajuste. Sem medida, sem sugestão."""
    if ram_total_mb is None or ram_total_mb <= 0:
        return None
    return max(1, (ram_total_mb - reserva_mb) // por_agente_mb)
