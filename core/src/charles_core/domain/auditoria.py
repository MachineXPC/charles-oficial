"""Consulta da auditoria (V3, NUC-05): o filtro, validado aqui, e nada mais.

A auditoria tem logins, IPs, trocas de modo e decisões: só a pessoa no painel desbloqueado vê
(a rota garante). O filtro é pequeno de propósito: prefixo do evento, texto livre (sem sintaxe),
intervalo de datas e paginação por id ("antes de"), que não pula nem repete linhas quando entram
eventos novos enquanto o Daniel lê."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from .errors import ValidationFailedError

LIMITE_PADRAO = 100
LIMITE_MAX = 500
TEXTO_MAX = 100
_EVENTO = re.compile(r"^[a-z0-9_]{1,40}$")


@dataclass(frozen=True, slots=True)
class FiltroAuditoria:
    evento: str | None = None  # prefixo: "agente" pega agente_decisao, agentes_modo, agente_limite…
    texto: str | None = None  # procura no detalhe e no IP, sem diferenciar maiúsculas
    desde: datetime | None = None
    ate: datetime | None = None
    antes_de: int | None = None  # id: a próxima página começa abaixo dele
    limite: int = LIMITE_PADRAO


def filtro_auditoria(
    *,
    evento: str | None = None,
    texto: str | None = None,
    desde: datetime | None = None,
    ate: datetime | None = None,
    antes_de: int | None = None,
    limite: int = LIMITE_PADRAO,
) -> FiltroAuditoria:
    evento = (evento or "").strip().lower() or None
    if evento is not None and not _EVENTO.fullmatch(evento):
        raise ValidationFailedError("Evento inválido: use letras minúsculas, números e '_'.")
    texto = " ".join((texto or "").split()) or None
    if texto is not None and len(texto) > TEXTO_MAX:
        raise ValidationFailedError(f"Texto da busca com mais de {TEXTO_MAX} caracteres.")
    for d in (desde, ate):
        if d is not None and d.tzinfo is None:
            raise ValidationFailedError("Datas precisam de fuso (ex.: 2026-11-28T08:00:00-03:00).")
    if desde is not None and ate is not None and desde > ate:
        raise ValidationFailedError("'desde' depois de 'até'.")
    if antes_de is not None and antes_de < 1:
        raise ValidationFailedError("'antes_de' precisa ser um id positivo.")
    return FiltroAuditoria(evento, texto, desde, ate, antes_de, max(1, min(limite, LIMITE_MAX)))
