"""Status e reinício dos serviços do Charles: lista fechada, auditado, com intervalo mínimo.

Um reinício tem três desfechos, e cada um fica registrado do jeito certo:
  ACEITO     o systemd aceitou o pedido (polkit autorizou e o job entrou na fila)
             → auditoria "service_restart", intervalo mínimo de 60 s passa a valer;
  AGENDADO   o próprio Charles Core: ele só pode reiniciar DEPOIS de responder ao pedido, então
             o pedido ao systemd sai em segundo plano → auditoria "service_restart_scheduled";
             se o systemd recusar, vira "service_restart_failed" e o intervalo é liberado;
  FALHOU     polkit recusou ou o systemd não respondeu → auditoria "service_restart_failed",
             SEM o intervalo de 60 s (só uma espera curta contra repetição em rajada).
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from ..domain.auth import Principal
from ..domain.errors import (
    NotFoundError,
    PermissionDeniedError,
    RateLimitedError,
    ServiceUnavailableError,
    UpstreamUnavailableError,
)
from ..domain.services import CATALOG, CORE_UNIT, ManagedService, ServiceState, ServiceStatus
from .cache import AsyncTTLCache
from .ports import AuditLog, Clock, ServiceManager

log = logging.getLogger(__name__)


class RestartOutcome(StrEnum):
    ACCEPTED = "accepted"
    SCHEDULED = "scheduled"


@dataclass(frozen=True, slots=True)
class RestartResult:
    service: ManagedService
    outcome: RestartOutcome
    message: str


class ServiceControl:
    def __init__(
        self,
        manager: ServiceManager,
        audit: AuditLog,
        clock: Clock,
        cache: AsyncTTLCache,
        enabled: bool = True,
        cooldown_seconds: float = 60.0,
        failure_backoff_seconds: float = 10.0,
        self_restart_delay: float = 0.8,
        catalog: Sequence[ManagedService] = CATALOG,
        monotonic: Callable[[], float] = time.monotonic,
        self_unit: str = CORE_UNIT,
    ) -> None:
        self._manager = manager
        self._audit = audit
        self._clock = clock
        self._cache = cache
        self.enabled = enabled
        self._cooldown = cooldown_seconds
        self._failure_backoff = failure_backoff_seconds
        self._self_delay = self_restart_delay
        self._catalog = {s.key: s for s in catalog}
        self._now = monotonic
        self._self_unit = self_unit
        self._last_accepted: dict[str, float] = {}
        self._last_failure: dict[str, float] = {}
        self._in_flight: set[str] = set()
        self._pending: set[asyncio.Task[None]] = set()

    def catalog(self) -> list[ManagedService]:
        return list(self._catalog.values())

    async def statuses(self) -> list[ServiceStatus]:
        return await self._cache.get_or_load("services", self._load, 5.0)

    async def _load(self) -> list[ServiceStatus]:
        try:
            raw = await self._manager.status([s.unit for s in self._catalog.values()])
        except UpstreamUnavailableError:
            return [ServiceStatus(s, ServiceState.UNKNOWN) for s in self._catalog.values()]
        return [raw.get(s.unit, ServiceStatus(s, ServiceState.UNKNOWN)) for s in self._catalog.values()]

    # ------------------------------------------------------------------ reinício
    def _check_allowed(self, key: str, principal: Principal) -> ManagedService:
        if not self.enabled:
            raise PermissionDeniedError("Ações de reinício estão desativadas na configuração ([actions]).")
        service = self._catalog.get(key)
        if service is None:
            raise NotFoundError(f"Serviço '{key}' não está na lista do Charles.")
        if principal.kind == "token" and not service.allow_token:
            raise PermissionDeniedError(f"'{service.label}' só pode ser reiniciado por uma pessoa, no painel.")
        now = self._now()
        if key in self._in_flight:
            raise RateLimitedError(f"Já há um reinício de '{service.label}' em andamento.", 5)
        last = self._last_accepted.get(key)
        if last is not None and now - last < self._cooldown:
            raise RateLimitedError(
                f"'{service.label}' foi reiniciado há pouco. Aguarde um minuto.", int(self._cooldown - (now - last))
            )
        failed = self._last_failure.get(key)
        if failed is not None and now - failed < self._failure_backoff:
            raise RateLimitedError(
                f"O último pedido para '{service.label}' falhou há instantes. Tente de novo em alguns segundos.",
                int(self._failure_backoff - (now - failed)),
            )
        return service

    def _record_failure(self, service: ManagedService, who: str, ip: str | None, reason: str) -> None:
        self._last_failure[service.key] = self._now()
        self._last_accepted.pop(service.key, None)
        self._audit.record("service_restart_failed", self._clock.now(), ip, f"{service.unit} por {who}: {reason}"[:500])

    async def restart(self, key: str, principal: Principal, ip: str | None) -> RestartResult:
        service = self._check_allowed(key, principal)
        # Daqui até o fim não há "await" antes de marcar: dois pedidos simultâneos não passam juntos.
        self._in_flight.add(key)
        if service.unit == self._self_unit:
            return self._schedule_self_restart(service, principal.subject, ip)
        try:
            await self._manager.restart(service.unit)
        except PermissionDeniedError as exc:
            self._record_failure(service, principal.subject, ip, str(exc))
            raise
        except UpstreamUnavailableError as exc:
            self._record_failure(service, principal.subject, ip, str(exc))
            raise ServiceUnavailableError(
                f"O systemd não respondeu ao pedido de reinício de '{service.label}'. Tente de novo."
            ) from exc
        finally:
            self._in_flight.discard(key)
            self._cache.invalidate("services")
        self._last_accepted[key] = self._now()
        self._audit.record(
            "service_restart",
            self._clock.now(),
            ip,
            f"{service.unit} aceito pelo systemd (pedido por {principal.subject})",
        )
        return RestartResult(service, RestartOutcome.ACCEPTED, f"Reiniciando: {service.label} (pedido aceito).")

    def _schedule_self_restart(self, service: ManagedService, who: str, ip: str | None) -> RestartResult:
        # O intervalo vale já (evita uma fila de pedidos), mas é liberado se o systemd recusar.
        self._last_accepted[service.key] = self._now()
        self._audit.record(
            "service_restart_scheduled",
            self._clock.now(),
            ip,
            f"{service.unit} (pedido por {who}; sai após a resposta)",
        )
        task = asyncio.create_task(self._self_restart(service, who, ip))
        self._pending.add(task)
        task.add_done_callback(self._pending.discard)
        return RestartResult(
            service,
            RestartOutcome.SCHEDULED,
            f"Reiniciando: {service.label}. O painel fica alguns segundos fora do ar e volta sozinho.",
        )

    async def _self_restart(self, service: ManagedService, who: str, ip: str | None) -> None:
        try:
            await asyncio.sleep(self._self_delay)  # deixa a resposta HTTP sair antes
            await self._manager.restart(service.unit)
        except (PermissionDeniedError, UpstreamUnavailableError) as exc:
            log.error("reinício de %s não foi aceito: %s", service.unit, exc)
            self._record_failure(service, who, ip, str(exc))
        finally:
            self._in_flight.discard(service.key)
            self._cache.invalidate("services")
