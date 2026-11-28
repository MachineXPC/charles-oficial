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


# ------------------------------------------------------------------ arquivos (NUC-11)
# Busca LITERAL (sem regex: um padrão do Daniel não vira backtracking caro no hardware pequeno) dentro
# das raízes configuradas. Arquivo com cara de segredo nunca entra, mesmo dentro de uma raiz.
TERMO_ARQUIVO_MIN = 2
ACHADOS_ARQUIVO_MAX = 200
LINHA_ARQUIVO_MAX = 300

_ARQUIVO_SEGREDO = re.compile(
    r"(^|/)(\.[^/]+"  # qualquer arquivo ou pasta oculta: .env, .ssh, .git, .netrc…
    r"|id_(rsa|dsa|ecdsa|ed25519)[^/]*"
    r"|[^/]*\.(pem|key|p12|pfx|kdbx|keystore|crt)"
    # "token"/"senha" ficam de fora de propósito: barrariam código comum (tokens.py); o conteúdo
    # de cada linha ainda passa por ocultar_segredos.
    r"|[^/]*(secret|segredo|credential)[^/]*"
    r"|node_modules|__pycache__)(/|$)",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class AchadoArquivo:
    raiz: str
    caminho: str  # relativo à raiz, com "/"
    linha: int
    trechos: tuple[Trecho, ...]


def termo_arquivo(texto: str) -> str:
    """O texto vira um termo literal de uma linha. Erro se ficar curto demais (achado demais)."""
    termo = " ".join(texto[:CONSULTA_MAX].split())
    if len(termo) < TERMO_ARQUIVO_MIN:
        raise ValidationFailedError(f"Digite pelo menos {TERMO_ARQUIVO_MIN} caracteres para buscar em arquivos.")
    return termo


def arquivo_proibido(caminho: str) -> bool:
    """Caminho relativo à raiz. Na dúvida, proíbe (falha fechada)."""
    partes = caminho.replace("\\", "/").split("/")
    if not caminho or caminho.startswith("/") or ".." in partes:
        return True
    return _ARQUIVO_SEGREDO.search(caminho.replace("\\", "/")) is not None


def destacar_literal(linha: str, termo: str) -> tuple[Trecho, ...]:
    """Pedaços da linha com o termo destacado (sem diferenciar maiúsculas), para o front pintar com <mark>."""
    if not termo:
        return (Trecho(linha, False),) if linha else ()
    trechos: list[Trecho] = []
    baixa, alvo, i = linha.casefold(), termo.casefold(), 0
    # casefold pode mudar o tamanho (ß → ss); aí só não destaca, para não cortar letra no meio.
    if len(baixa) != len(linha):
        return (Trecho(linha, False),)
    while (j := baixa.find(alvo, i)) >= 0:
        if j > i:
            trechos.append(Trecho(linha[i:j], False))
        trechos.append(Trecho(linha[j : j + len(alvo)], True))
        i = j + len(alvo)
    if i < len(linha):
        trechos.append(Trecho(linha[i:], False))
    return tuple(trechos)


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
