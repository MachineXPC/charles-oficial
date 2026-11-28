"""Busca universal (V3, NUC-11): regras puras.

O texto digitado pelo Daniel NUNCA vai cru para o FTS5: a sintaxe dele (aspas, NEAR, OR, '*', ':')
daria erro ou resultados estranhos. Aqui cada palavra vira um termo entre aspas com prefixo
("pal"* acha "palavra"), e todos precisam aparecer (E)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from .errors import ValidationFailedError

TERMOS_MAX = 8
TERMO_MAX = 40
CONSULTA_MAX = 200
# Marcadores que o snippet() do SQLite põe em volta do trecho achado. Caracteres de controle não
# aparecem no texto indexado (limpar_texto os remove), então não há confusão com o conteúdo.
INICIO = "\x02"
FIM = "\x03"

_PALAVRA = re.compile(r"\w+", re.UNICODE)


class Fonte(StrEnum):
    DECISAO = "decisao"
    MENSAGEM = "mensagem"
    CAIXA_PRETA = "caixa_preta"
    AUDITORIA = "auditoria"
    NOTA = "nota"
    MISSAO = "missao"


# A auditoria tem logins, IPs e trocas de modo: só a pessoa no painel vê (nunca um token).
FONTES_PAINEL = frozenset({Fonte.AUDITORIA})


@dataclass(frozen=True, slots=True)
class Trecho:
    texto: str
    destaque: bool


@dataclass(frozen=True, slots=True)
class Resultado:
    fonte: Fonte
    ref: int
    agente: str | None
    em: datetime
    titulo: str
    trechos: tuple[Trecho, ...]


def montar_consulta(texto: str) -> str:
    """Do que o Daniel digitou para uma consulta FTS5 segura. Erro se não sobrar palavra."""
    palavras = _PALAVRA.findall(texto[:CONSULTA_MAX].casefold())
    termos = list(dict.fromkeys(p[:TERMO_MAX] for p in palavras))[:TERMOS_MAX]
    if not termos:
        raise ValidationFailedError("Digite pelo menos uma palavra para buscar.")
    # \w não casa aspas, então nenhum termo pode fechar a aspa e injetar sintaxe.
    return " ".join(f'"{t}"*' for t in termos)


def separar_trechos(marcado: str) -> tuple[Trecho, ...]:
    """Transforma o snippet com marcadores em pedaços (o front pinta os destacados com <mark>,
    sem innerHTML). Pedaços vazios somem."""
    trechos: list[Trecho] = []
    for i, parte in enumerate(marcado.split(INICIO)):
        if i == 0:
            if parte:
                trechos.append(Trecho(parte.replace(FIM, ""), False))
            continue
        achado, _, resto = parte.partition(FIM)
        if achado:
            trechos.append(Trecho(achado, True))
        if resto:
            trechos.append(Trecho(resto.replace(FIM, ""), False))
    return tuple(trechos)
