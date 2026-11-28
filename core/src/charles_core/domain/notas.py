"""Notas e memória do Charles (V3, NUC-12): regras puras.

R11 — conteúdo de agente é DADO, não instrução. Um agente só SUGERE notas: elas nascem
"sugerida" e só o Daniel as promove. E nenhuma nota (nem as do Daniel) chega a um agente sem a
marca "usar como contexto", que só o Daniel liga, nota por nota. Assim um agente não consegue
plantar texto que vire instrução para outro agente."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

from .errors import ConflictError, ValidationFailedError

TITULO_MAX = 120
TEXTO_MAX = 4000
TAGS_MAX = 10
SUGESTOES_MAX = 20  # pendentes por agente: um agente em laço não enche a fila do Daniel

_TAG = re.compile(r"^[a-z0-9][a-z0-9-]{0,23}$")
_ALVO = re.compile(r"^[a-z0-9][a-z0-9._-]{0,39}$")


class Escopo(StrEnum):
    GLOBAL = "global"
    PROJETO = "projeto"
    AGENTE = "agente"


class Origem(StrEnum):
    DANIEL = "daniel"
    AGENTE = "agente"


class EstadoNota(StrEnum):
    ATIVA = "ativa"
    SUGERIDA = "sugerida"  # veio de agente e espera o Daniel
    REJEITADA = "rejeitada"


@dataclass(frozen=True, slots=True)
class Nota:
    id: int
    escopo: Escopo
    alvo: str | None  # projeto ou agente; None no global
    titulo: str
    texto: str
    tags: tuple[str, ...]
    origem: Origem
    estado: EstadoNota
    contexto: bool  # "usar como contexto": só o Daniel liga
    autor: str
    criada_em: datetime
    atualizada_em: datetime


def validar_escopo(escopo: Escopo, alvo: str | None) -> str | None:
    if escopo is Escopo.GLOBAL:
        if alvo:
            raise ValidationFailedError("Nota global não tem projeto nem agente.")
        return None
    limpo = (alvo or "").strip().lower()
    if not _ALVO.fullmatch(limpo):
        raise ValidationFailedError(f"Diga qual {escopo.value} (a-z, 0-9, '.', '_' e '-', até 40).")
    return limpo


def normalizar_tags(tags: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    limpas = tuple(dict.fromkeys(t.strip().lower().lstrip("#") for t in tags if t.strip()))
    if len(limpas) > TAGS_MAX:
        raise ValidationFailedError(f"No máximo {TAGS_MAX} tags.")
    for t in limpas:
        if not _TAG.fullmatch(t):
            raise ValidationFailedError(f"Tag inválida: '{t}' (a-z, 0-9 e '-', até 24).")
    return limpas


def promover(n: Nota, em: datetime) -> Nota:
    """Sugestão de agente vira nota ativa. NÃO liga o "usar como contexto": é outro passo."""
    if n.estado is not EstadoNota.SUGERIDA:
        raise ConflictError("Só uma sugestão pode ser promovida.")
    return replace(n, estado=EstadoNota.ATIVA, atualizada_em=em)


def rejeitar(n: Nota, em: datetime) -> Nota:
    if n.estado is not EstadoNota.SUGERIDA:
        raise ConflictError("Só uma sugestão pode ser rejeitada.")
    return replace(n, estado=EstadoNota.REJEITADA, contexto=False, atualizada_em=em)


def marcar_contexto(n: Nota, usar: bool, em: datetime) -> Nota:
    if usar and n.estado is not EstadoNota.ATIVA:
        raise ConflictError("Promova a sugestão antes de usá-la como contexto.")
    return replace(n, contexto=usar, atualizada_em=em)


def pode_ir_para_agente(n: Nota) -> bool:
    """A única porta de uma nota para dentro do prompt de um agente (R11)."""
    return n.estado is EstadoNota.ATIVA and n.contexto


def contexto_para(notas: list[Nota], agente: str, projeto: str | None = None) -> list[Nota]:
    """Notas que valem para este agente: globais, do projeto dele e dele mesmo, e só as marcadas."""

    def vale(n: Nota) -> bool:
        if n.escopo is Escopo.GLOBAL:
            return True
        if n.escopo is Escopo.AGENTE:
            return n.alvo == agente
        return projeto is not None and n.alvo == projeto

    return [n for n in notas if pode_ir_para_agente(n) and vale(n)]
