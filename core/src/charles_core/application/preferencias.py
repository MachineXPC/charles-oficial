"""Preferências do painel por usuário (NUC-30, NUC-33): edição, tema, densidade, atalhos, perfis.

Ficam no servidor (não no navegador) para valerem em todas as janelas e monitores e sobreviverem a
reinício. Lista FECHADA de chaves, cada uma com validação própria: o painel não consegue guardar
qualquer coisa, e nada daqui vira instrução para agente."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import datetime
from typing import Any

from ..domain.errors import ValidationFailedError
from .barramento import Barramento
from .ports import Clock, PreferenciasRepository

VALOR_MAX = 8000
_ATALHO_RE = re.compile(r"^[a-z0-9:._-]{1,60}$")
_TECLA_RE = re.compile(r"^(Ctrl\+|Alt\+|Shift\+|Meta\+){0,3}[A-Za-z0-9.,;/\[\]\\`'=+\-]{1,10}$")


def _escolha(*opcoes: str) -> Callable[[Any], Any]:
    def validar(v: Any) -> Any:
        if v not in opcoes:
            raise ValidationFailedError(f"Use um destes valores: {', '.join(opcoes)}.")
        return v

    return validar


def _fonte(v: Any) -> Any:
    if not isinstance(v, int) or isinstance(v, bool) or not 12 <= v <= 22:
        raise ValidationFailedError("Tamanho de fonte entre 12 e 22.")
    return v


def _atalhos(v: Any) -> Any:
    if not isinstance(v, dict) or len(v) > 80:
        raise ValidationFailedError("Atalhos: um objeto {ação: tecla}, até 80.")
    for acao, tecla in v.items():
        if not _ATALHO_RE.fullmatch(str(acao)) or not isinstance(tecla, str) or not _TECLA_RE.fullmatch(tecla):
            raise ValidationFailedError(f"Atalho inválido: {acao}.")
    return v


def _layout(v: Any) -> Any:
    # Perfis de layout: {"<sistema>.<edição>": {"recolhidos": [...], "visao": "..."}}. Só formato.
    if not isinstance(v, dict) or len(v) > 12:
        raise ValidationFailedError("Perfis de layout: um objeto com até 12 entradas.")
    for chave, perfil in v.items():
        if not re.fullmatch(r"^[a-z0-9]{1,10}\.[a-z0-9]{1,10}$", str(chave)) or not isinstance(perfil, dict):
            raise ValidationFailedError(f"Perfil de layout inválido: {chave}.")
    return v


def _recentes(v: Any) -> Any:
    if not isinstance(v, list) or len(v) > 20 or not all(isinstance(x, str) and _ATALHO_RE.fullmatch(x) for x in v):
        raise ValidationFailedError("Recentes: lista de até 20 ids de ação.")
    return v


def _momento(v: Any) -> Any:
    """Data/hora ISO (ex.: a última vez que o Daniel viu o resumo das missões) ou null."""
    if v is None:
        return None
    if not isinstance(v, str) or len(v) > 40:
        raise ValidationFailedError("Use uma data/hora ISO.")
    try:
        datetime.fromisoformat(v)
    except ValueError:
        raise ValidationFailedError("Use uma data/hora ISO.") from None
    return v


VALIDADORES: dict[str, Callable[[Any], Any]] = {
    "missoes_visto_em": _momento,
    "ui": _escolha("v2", "v3"),
    "edicao": _escolha("auto", "1tela", "3telas"),
    "tema": _escolha("escuro", "claro"),
    "densidade": _escolha("auto", "baixa", "media", "alta"),
    "movimento": _escolha("auto", "reduzido"),
    "fonte": _fonte,
    "atalhos": _atalhos,
    "layout": _layout,
    "recentes": _recentes,
}
PADROES: dict[str, Any] = {
    "ui": "v2",  # a etapa 8 troca para v3
    "edicao": "auto",
    "tema": "escuro",
    "densidade": "auto",
    "movimento": "auto",
    "fonte": 15,
    "atalhos": {},
    "layout": {},
    "recentes": [],
    "missoes_visto_em": None,
}


class PreferenciasService:
    def __init__(self, repo: PreferenciasRepository, clock: Clock, barramento: Barramento) -> None:
        self._repo = repo
        self._clock = clock
        self._barramento = barramento

    def todas(self, usuario: str | None) -> dict[str, Any]:
        """Padrões + o que o usuário gravou. Valor gravado que ficou inválido volta ao padrão."""
        saida = dict(PADROES)
        if usuario is None:
            return saida
        for chave, bruto in self._repo.todas(usuario).items():
            if chave not in VALIDADORES:
                continue
            try:
                saida[chave] = VALIDADORES[chave](json.loads(bruto))
            except (ValueError, ValidationFailedError):
                continue
        return saida

    def gravar(self, usuario: str, chave: str, valor: Any) -> dict[str, Any]:
        validar = VALIDADORES.get(chave)
        if validar is None:
            raise ValidationFailedError(f"Preferência desconhecida: {chave}.")
        limpo = validar(valor)
        bruto = json.dumps(limpo, ensure_ascii=False, separators=(",", ":"))
        if len(bruto) > VALOR_MAX:
            raise ValidationFailedError("Preferência grande demais.")
        self._repo.gravar(usuario, chave, bruto, self._clock.now())
        self._barramento.publicar("preferencias")
        return self.todas(usuario)

    def restaurar(self, usuario: str, chave: str) -> dict[str, Any]:
        if chave not in VALIDADORES:
            raise ValidationFailedError(f"Preferência desconhecida: {chave}.")
        self._repo.apagar(usuario, chave)
        self._barramento.publicar("preferencias")
        return self.todas(usuario)
