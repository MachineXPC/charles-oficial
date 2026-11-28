"""Consulta da auditoria (V3, NUC-05), só leitura.

O detalhe já foi gravado curto e, nas ações de agente, sanitizado. Mesmo assim, a saída passa de
novo por limpar_texto (R4): pega o que foi gravado antes de uma regra nova de segredo e eventos
antigos da V1/V2 que não passavam pelo filtro."""

from __future__ import annotations

from dataclasses import replace

from ..domain.agentes import limpar_texto
from ..domain.auditoria import FiltroAuditoria
from .ports import AuditEntry, AuditoriaConsulta

DETALHE_MAX = 500


class AuditoriaService:
    def __init__(self, consulta: AuditoriaConsulta) -> None:
        self._consulta = consulta

    def consultar(self, filtro: FiltroAuditoria) -> list[AuditEntry]:
        return [
            replace(e, detail=limpar_texto(e.detail, DETALHE_MAX, uma_linha=True) or "")
            for e in self._consulta.consultar(filtro)
        ]

    def eventos(self) -> list[str]:
        return self._consulta.eventos()
