"""Grafo de código da Cabine (CAB-12). Só lê, só quando o Daniel pede (nada em segundo plano, R12):
cada chamada percorre a worktree uma vez, com os tetos do leitor. A worktree passa pela mesma
conferência de raízes da revisão (o caminho vem do agente e nunca é confiável sozinho)."""

from __future__ import annotations

from pathlib import Path

from ..domain.grafo_codigo import GrafoCodigo, montar_grafo
from .ports import LeitorCodigoPort
from .revisao import RevisaoService


class GrafoCodigoService:
    def __init__(self, revisao: RevisaoService, leitor: LeitorCodigoPort) -> None:
        self._revisao = revisao
        self._leitor = leitor

    def grafo(self, agente: str) -> tuple[GrafoCodigo, bool, int]:
        """(grafo, parou no teto de arquivos, arquivos lidos)."""
        arquivos, parou = self._leitor.ler(Path(self._revisao.worktree(agente)))
        return montar_grafo(arquivos), parou, len(arquivos)
