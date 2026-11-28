"""Consulta da auditoria (V3, NUC-05), só leitura — e o registro das macros (OFI-14).

O detalhe já foi gravado curto e, nas ações de agente, sanitizado. Mesmo assim, a saída passa de
novo por limpar_texto (R4): pega o que foi gravado antes de uma regra nova de segredo e eventos
antigos da V1/V2 que não passavam pelo filtro.

As macros rodam no navegador (são ações do painel em sequência), mas cada execução precisa ficar
na auditoria: o front grava aqui ANTES de rodar o primeiro passo e não roda se a gravação falhar."""

from __future__ import annotations

from dataclasses import replace

from ..domain.agentes import limpar_texto
from ..domain.auditoria import FiltroAuditoria
from ..domain.macros import Macro, detalhe_auditoria, validar_macro
from .ports import AuditEntry, AuditLog, AuditoriaConsulta, Clock

DETALHE_MAX = 500


class AuditoriaService:
    def __init__(self, consulta: AuditoriaConsulta, log: AuditLog | None = None, clock: Clock | None = None) -> None:
        self._consulta = consulta
        self._log = log
        self._clock = clock

    def consultar(self, filtro: FiltroAuditoria) -> list[AuditEntry]:
        return [
            replace(e, detail=limpar_texto(e.detail, DETALHE_MAX, uma_linha=True) or "")
            for e in self._consulta.consultar(filtro)
        ]

    def eventos(self) -> list[str]:
        return self._consulta.eventos()

    def registrar_macro(self, quem: str, nome: object, passos: object, ip: str | None) -> Macro:
        m = validar_macro(nome, passos)
        if self._log is None or self._clock is None:
            raise RuntimeError("auditoria sem gravação configurada")
        self._log.record("macro_executada", self._clock.now(), ip, detalhe_auditoria(quem, m))
        return m
