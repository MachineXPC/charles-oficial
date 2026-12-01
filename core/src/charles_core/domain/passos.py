"""Passo a passo da Cabine (V3, CAB-03): quando um passo do plano do agente acaba de ser concluído.

O plano vem do TodoWrite do agente (fonte do progresso real). A regra só compara o plano anterior
com o novo: um passo que não estava "feito" e agora está. Se TODOS ficaram feitos, não é hora de
parar (o agente vai encerrar a vez sozinho)."""

from __future__ import annotations

from .agentes import EstadoPasso, Passo


def passo_concluido(antes: tuple[Passo, ...], depois: tuple[Passo, ...]) -> str | None:
    """Texto do passo que acabou de ficar feito, ou None. Compara pelo texto (o agente pode
    reordenar o plano); com textos repetidos, pela contagem."""
    if not depois or all(p.estado is EstadoPasso.FEITO for p in depois):
        return None
    feitos_antes: dict[str, int] = {}
    for p in antes:
        if p.estado is EstadoPasso.FEITO:
            feitos_antes[p.texto] = feitos_antes.get(p.texto, 0) + 1
    for p in depois:
        if p.estado is not EstadoPasso.FEITO:
            continue
        if feitos_antes.get(p.texto, 0) > 0:
            feitos_antes[p.texto] -= 1
        else:
            return p.texto
    return None
