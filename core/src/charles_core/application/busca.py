"""Busca universal (V3, NUC-11): decisões, mensagens, caixa-preta (a atividade) e auditoria.

O índice guarda cópia de textos que já foram sanitizados ao gravar (R4). Mesmo assim, cada pedaço
mostrado passa de novo por ocultar_segredos: se uma regra nova de segredo for criada depois, o que
foi gravado antes dela também sai escondido na tela."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from ..domain.agentes import limpar_linha, limpar_texto
from ..domain.busca import (
    ACHADOS_ARQUIVO_MAX,
    FONTES_PAINEL,
    LINHA_ARQUIVO_MAX,
    AchadoArquivo,
    Fonte,
    Resultado,
    Trecho,
    arquivo_proibido,
    destacar_literal,
    montar_consulta,
    termo_arquivo,
)
from ..domain.errors import ValidationFailedError
from .ports import BuscaArquivosPort, BuscaRepository

LIMITE_MAX = 100
SEM_RAIZES = "Busca em arquivos desligada: configure [agentes] repositorios ou raizes_git no core.toml."


class BuscaService:
    def __init__(
        self,
        repo: BuscaRepository,
        arquivos: BuscaArquivosPort | None = None,
        raizes: tuple[Path, ...] = (),
    ) -> None:
        self._repo = repo
        self._arquivos = arquivos
        self._raizes = raizes

    def raizes_arquivos(self) -> list[str]:
        return [str(r) for r in self._raizes] if self._arquivos is not None else []

    def buscar_arquivos(self, texto: str, *, limite: int = 50) -> list[AchadoArquivo]:
        """Só a sessão do painel chama (a rota garante): o conteúdo de um arquivo não é para token.
        A porta devolve a linha crua; aqui ela é filtrada (caminho proibido some) e sanitizada (R4)."""
        if self._arquivos is None or not self._raizes:
            raise ValidationFailedError(SEM_RAIZES)
        termo = termo_arquivo(texto)
        limite = max(1, min(limite, ACHADOS_ARQUIVO_MAX))
        achados: list[AchadoArquivo] = []
        for raiz in self._raizes:
            if len(achados) >= limite:
                break
            for caminho, linha, conteudo in self._arquivos.buscar(raiz, termo, limite - len(achados)):
                if arquivo_proibido(caminho):
                    continue
                limpo = limpar_linha(conteudo.strip(), LINHA_ARQUIVO_MAX)
                achados.append(AchadoArquivo(str(raiz), caminho, linha, destacar_literal(limpo, termo)))
        return achados[:limite]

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
