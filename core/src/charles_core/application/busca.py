"""Busca universal (V3, NUC-11): decisões, mensagens, caixa-preta (a atividade) e auditoria.

O índice guarda cópia de textos que já foram sanitizados ao gravar (R4). Mesmo assim, cada pedaço
mostrado passa de novo por ocultar_segredos: se uma regra nova de segredo for criada depois, o que
foi gravado antes dela também sai escondido na tela."""

from __future__ import annotations

from dataclasses import replace

from ..domain.agentes import limpar_texto
from ..domain.busca import FONTES_PAINEL, Fonte, Resultado, Trecho, montar_consulta
from .ports import BuscaRepository

LIMITE_MAX = 100


class BuscaService:
    def __init__(self, repo: BuscaRepository) -> None:
        self._repo = repo

    def buscar(
        self,
        texto: str,
        *,
        painel: bool,
        fontes: frozenset[Fonte] | None = None,
        agente: str | None = None,
        limite: int = 30,
    ) -> list[Resultado]:
        """painel=False (um token, ex. o MCP) nunca vê a auditoria, nem se pedir."""
        consulta = montar_consulta(texto)
        permitidas = frozenset(Fonte) if painel else frozenset(Fonte) - FONTES_PAINEL
        pedidas = permitidas if fontes is None else fontes & permitidas
        achados = self._repo.buscar(consulta, pedidas, max(1, min(limite, LIMITE_MAX)), agente)
        return [_sanitizado(r) for r in achados]


def _sanitizado(r: Resultado) -> Resultado:
    trechos = tuple(Trecho(limpo, t.destaque) for t in r.trechos if (limpo := _limpo(t.texto, 400)) is not None)
    return replace(r, titulo=_limpo(r.titulo, 300) or "", trechos=trechos)


def _limpo(texto: str, limite: int) -> str | None:
    """Como limpar_texto, mas preserva os espaços das pontas (os pedaços são colados na tela)."""
    if not texto.strip():
        return texto if texto else None
    limpo = limpar_texto(texto, limite, uma_linha=True)
    if limpo is None:
        return None
    antes = " " if texto[0].isspace() else ""
    depois = " " if texto[-1].isspace() else ""
    return antes + limpo + depois
