"""Serviços que o Charles pode reiniciar: uma lista FECHADA, definida no código.

Nada de comando livre: só o verbo "restart", só nestas units. No sistema, uma regra do
polkit repete a mesma lista — mesmo um bug aqui não daria poder sobre outras units."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class ServiceState(StrEnum):
    ACTIVE = "active"
    ACTIVATING = "activating"
    DEACTIVATING = "deactivating"
    RELOADING = "reloading"
    INACTIVE = "inactive"
    FAILED = "failed"
    UNKNOWN = "unknown"

    @classmethod
    def parse(cls, raw: str) -> ServiceState:
        try:
            return cls(raw.strip())
        except ValueError:
            return cls.UNKNOWN


@dataclass(frozen=True, slots=True)
class ManagedService:
    key: str
    unit: str
    label: str
    description: str
    allow_token: bool  # pode ser pedido pelo Claude (token de API) ou só por uma pessoa no painel?


CORE_UNIT = "charles-core.service"  # o próprio Core: reinicia só DEPOIS de responder

CATALOG: tuple[ManagedService, ...] = (
    ManagedService(
        "claude",
        "charles-claude.service",
        "Sessão do Claude",
        "Reabre o Claude Code; a conversa continua de onde parou.",
        allow_token=False,  # o próprio Claude não derruba a sessão em que está conversando
    ),
    ManagedService("terminal", "charles-ttyd.service", "Terminal web", "Reconecta o terminal do painel.", True),
    ManagedService("agent", "charles-agent.service", "Agente do backend", "Coleta de conexões e bloqueios.", True),
    ManagedService(
        "core", "charles-core.service", "Charles Core", "API e painel (fica alguns segundos fora do ar).", True
    ),
)


@dataclass(frozen=True, slots=True)
class ServiceStatus:
    service: ManagedService
    state: ServiceState
    sub_state: str = ""
    since: datetime | None = None
    restarts: int | None = None

    @property
    def healthy(self) -> bool:
        return self.state in (ServiceState.ACTIVE, ServiceState.ACTIVATING, ServiceState.RELOADING)
