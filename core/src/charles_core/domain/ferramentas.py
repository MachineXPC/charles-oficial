"""Ferramentas do Nemotron: domínio puro para aprovação e execução.

Este módulo define os contratos para o fluxo de aprovação e execução de ferramentas
pelo Nemotron, garantindo que:
- A aprovação exige PIN da sessão do painel (R3)
- A execução só ocorre após aprovação válida
- A aprovação expira e não pode ser reutilizada
- Tudo é auditado
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4


@dataclass(frozen=True, slots=True)
class AprovacaoFerramenta:
    """Uma aprovação pendente ou concedida para execução de ferramenta."""

    id: str
    ferramenta: str
    argumentos: dict[str, Any]
    agente: str | None
    missao: int | None
    solicitante: str  # quem pediu a aprovação (o Nemotron)
    criada_em: datetime
    aprovador: str | None = None  # quem aprovou (o Daniel)
    aprovada_em: datetime | None = None
    expiracao: datetime | None = None
    usada: bool = False

    @property
    def expirada(self) -> bool:
        if self.expiracao is None:
            return False
        return datetime.now() >= self.expiracao

    @property
    def pendente(self) -> bool:
        return self.aprovadora is None and not self.expirada

    @property
    def aprovadora(self) -> str | None:
        return self.aprovador


@dataclass(frozen=True, slots=True)
class SolicitacaoAprovacao:
    """Solicitação de aprovação para execução de ferramenta."""

    ferramenta: str
    argumentos: dict[str, Any]
    agente: str | None
    missao: int | None
    solicitante: str
    ttl_segundos: int = 300  # 5 minutos padrão


def criar_aprovacao(solicitacao: SolicitacaoAprovacao, agora: datetime | None = None) -> AprovacaoFerramenta:
    """Cria uma nova aprovação pendente."""
    agora = agora or datetime.now()
    return AprovacaoFerramenta(
        id=uuid4().hex[:16],
        ferramenta=solicitacao.ferramenta,
        argumentos=solicitacao.argumentos,
        agente=solicitacao.agente,
        missao=solicitacao.missao,
        solicitante=solicitacao.solicitante,
        criada_em=agora,
        expiracao=agora + timedelta(seconds=solicitacao.ttl_segundos),
    )


def aprovar(aprovacao: AprovacaoFerramenta, aprovador: str, agora: datetime | None = None) -> AprovacaoFerramenta:
    """Aprova uma solicitação pendente."""
    if aprovacao.expirada:
        raise ValueError("Aprovação expirada")
    if aprovacao.usada:
        raise ValueError("Aprovação já foi usada")
    if aprovacao.aprovadora is not None:
        raise ValueError("Aprovação já concedida")

    agora = agora or datetime.now()
    return AprovacaoFerramenta(
        id=aprovacao.id,
        ferramenta=aprovacao.ferramenta,
        argumentos=aprovacao.argumentos,
        agente=aprovacao.agente,
        missao=aprovacao.missao,
        solicitante=aprovacao.solicitante,
        aprovador=aprovador,
        criada_em=aprovacao.criada_em,
        aprovada_em=agora,
        expiracao=aprovacao.expiracao,
        usada=False,
    )


def usar_aprovacao(aprovacao: AprovacaoFerramenta, agora: datetime | None = None) -> AprovacaoFerramenta:
    """Marca a aprovação como usada (após execução)."""
    if aprovacao.aprovadora is None:
        raise ValueError("Aprovação não concedida")
    if aprovacao.usada:
        raise ValueError("Aprovação já foi usada")
    if aprovacao.expirada:
        raise ValueError("Aprovação expirada")

    agora = agora or datetime.now()
    return AprovacaoFerramenta(
        id=aprovacao.id,
        ferramenta=aprovacao.ferramenta,
        argumentos=aprovacao.argumentos,
        agente=aprovacao.agente,
        missao=aprovacao.missao,
        solicitante=aprovacao.solicitante,
        aprovador=aprovacao.aprovador,
        criada_em=aprovacao.criada_em,
        aprovada_em=aprovacao.aprovada_em,
        expiracao=aprovacao.expiracao,
        usada=True,
    )
