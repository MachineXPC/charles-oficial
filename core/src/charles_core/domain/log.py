"""Log ao vivo da Oficina (V3, OFI-07): filtro sobre a caixa-preta, validado aqui.

A caixa-preta já é o registro sanitizado de tudo (agentes e Charles), com limite de linhas e dias;
o log é só uma forma de ler, com filtros, sem guardar nada a mais (R12). `depois_de` serve para a
tela pedir só o que chegou desde a última leitura."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .agentes import validar_nome
from .errors import ValidationFailedError

LIMITE_MAX = 500
TEXTO_MAX = 100
TIPOS_MAX = 12
_TIPO = re.compile(r"^[a-z_]{1,30}$")


@dataclass(frozen=True, slots=True)
class FiltroLog:
    agente: str | None = None
    tipos: tuple[str, ...] = ()
    texto: str | None = None
    antes_de: int | None = None
    depois_de: int | None = None
    limite: int = 200


def filtro_log(
    *,
    agente: str | None = None,
    tipos: list[str] | None = None,
    texto: str | None = None,
    antes_de: int | None = None,
    depois_de: int | None = None,
    limite: int = 200,
) -> FiltroLog:
    tipos = tipos or []
    if len(tipos) > TIPOS_MAX or not all(_TIPO.fullmatch(t) for t in tipos):
        raise ValidationFailedError("Tipo de evento inválido.")
    texto = " ".join((texto or "").split()) or None
    if texto is not None and len(texto) > TEXTO_MAX:
        raise ValidationFailedError(f"Texto da busca com mais de {TEXTO_MAX} caracteres.")
    if antes_de is not None and depois_de is not None:
        raise ValidationFailedError("Use 'antes_de' (páginas antigas) ou 'depois_de' (o que chegou), não os dois.")
    return FiltroLog(
        validar_nome(agente) if agente else None,
        tuple(sorted(set(tipos))),
        texto,
        antes_de,
        depois_de,
        max(1, min(limite, LIMITE_MAX)),
    )
