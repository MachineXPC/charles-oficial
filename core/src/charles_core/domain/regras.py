"""Regras que o Daniel ensina (V3, CAB-08) e precedentes (CAB-09): regras puras.

Uma regra só pode PERGUNTAR (forçar a ida para a fila, mesmo onde o modo aprovaria leitura) ou
NEGAR (recusar na hora, com o motivo que o Daniel escreveu). NÃO EXISTE regra de aprovar (R2): o
tipo Efeito nem tem esse valor, e o banco recusa outro valor. As regras são avaliadas ANTES da
política do modo e só podem deixá-la mais restritiva."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from .agentes import Acao, Decisao, StatusDecisao, TipoDecisao
from .errors import ValidationFailedError

PADRAO_MAX = 200
MOTIVO_MAX = 300
PRECEDENTES_MAX = 5


class Efeito(StrEnum):
    PERGUNTAR = "perguntar"
    NEGAR = "negar"


class Casamento(StrEnum):
    CONTEM = "contem"  # o texto contém o padrão (sem diferenciar maiúsculas)
    COMECA = "comeca"  # o texto começa com o padrão
    REGEX = "regex"  # expressão regular (re.search, sem diferenciar maiúsculas)


@dataclass(frozen=True, slots=True)
class Regra:
    id: int
    efeito: Efeito
    casamento: Casamento
    padrao: str
    ferramenta: str | None  # None = qualquer ferramenta
    agente: str | None  # None = todos os agentes
    motivo: str  # o agente lê isto quando a regra nega
    ativa: bool
    criada_por: str
    criada_em: datetime


def validar_padrao(casamento: Casamento, padrao: str) -> str:
    p = padrao.strip()
    if not p or len(p) > PADRAO_MAX:
        raise ValidationFailedError(f"O padrão precisa ter de 1 a {PADRAO_MAX} caracteres.")
    if casamento is Casamento.REGEX:
        try:
            re.compile(p)
        except re.error as e:
            raise ValidationFailedError(f"Expressão regular inválida: {e}") from e
    return p


def casa(r: Regra, agente: str, ferramenta: str | None, texto: str) -> bool:
    if not r.ativa:
        return False
    if r.agente is not None and r.agente != agente:
        return False
    if r.ferramenta is not None and (ferramenta or "").lower() != r.ferramenta.lower():
        return False
    alvo = texto.strip().casefold()
    padrao = r.padrao.casefold()
    if r.casamento is Casamento.CONTEM:
        return padrao in alvo
    if r.casamento is Casamento.COMECA:
        return alvo.startswith(padrao)
    return re.search(r.padrao, texto, re.IGNORECASE) is not None


def primeira_regra(regras: Iterable[Regra], agente: str, ferramenta: str | None, texto: str) -> Regra | None:
    """Se mais de uma casar, NEGAR vence PERGUNTAR (a mais restritiva); empate: a mais antiga (menor id)."""
    casadas = [r for r in regras if casa(r, agente, ferramenta, texto)]
    if not casadas:
        return None
    return min(casadas, key=lambda r: (r.efeito is not Efeito.NEGAR, r.id))


def combinar(acao_do_modo: Acao, regra: Regra | None) -> Acao:
    """Aplica a regra por cima do modo. Nunca devolve APROVAR se o modo não devolveu."""
    if regra is None:
        return acao_do_modo
    if regra.efeito is Efeito.NEGAR:
        return Acao.NEGAR
    return Acao.ESPERAR


# ------------------------------------------------------------------ precedentes
_PALAVRA = re.compile(r"[^\s|;&()<>]+")


def assinatura(ferramenta: str | None, texto: str) -> str:
    """Chave grosseira para achar pedidos parecidos: a ferramenta + as 2 primeiras palavras do comando
    (ex.: "bash|git push"). Determinística e explicável; não tenta ser esperta."""
    corpo = texto.split(":", 1)[1] if ferramenta and texto.lower().startswith(ferramenta.lower() + ":") else texto
    palavras = _PALAVRA.findall(corpo.casefold())[:2]
    return f"{(ferramenta or '').casefold()}|{' '.join(palavras)}"


@dataclass(frozen=True, slots=True)
class Precedente:
    decisao_id: int
    agente: str
    status: StatusDecisao
    resolvida_em: datetime
    resposta: str | None


def precedentes(atual: Decisao, historico: Iterable[Decisao]) -> list[Precedente]:
    """Decisões que o DANIEL tomou (aprovou ou negou) em pedidos com a mesma assinatura. Só exibição:
    um precedente nunca decide nada sozinho. Expiradas e aprovações automáticas do modo ficam de fora."""
    if atual.tipo is not TipoDecisao.PERMISSAO:
        return []
    chave = assinatura(atual.ferramenta, atual.detalhe or atual.resumo)
    achados = [
        Precedente(d.id, d.agente, d.status, d.resolvida_em, d.resposta)
        for d in historico
        if d.id != atual.id
        and d.tipo is TipoDecisao.PERMISSAO
        and d.status in (StatusDecisao.APROVADA, StatusDecisao.NEGADA)
        and d.resolvida_em is not None
        and _pelo_daniel(d.resolvida_por)
        and assinatura(d.ferramenta, d.detalhe or d.resumo) == chave
    ]
    achados.sort(key=lambda p: p.resolvida_em, reverse=True)
    return achados[:PRECEDENTES_MAX]


def _pelo_daniel(por: str | None) -> bool:
    return bool(por) and not (por or "").startswith(("modo ", "regra #"))
