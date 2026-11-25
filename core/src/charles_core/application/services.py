from __future__ import annotations

import time
from collections.abc import Callable, Sequence

from ..domain.auth import Principal
from ..domain.errors import NotFoundError, PermissionDeniedError, RateLimitedError, UpstreamUnavailableError
from ..domain.services import CATALOG, ManagedService, ServiceState, ServiceStatus
from .cache import AsyncTTLCache
from .ports import AuditLog, Clock, ServiceManager


class ServiceControl:
    """Status e reinício dos serviços do Charles (lista fechada, auditado, com intervalo mínimo)."""

    def __init__(
        self,
        manager: ServiceManager,
        audit: AuditLog,
        clock: Clock,
        cache: AsyncTTLCache,
        enabled: bool = True,
        cooldown_seconds: float = 60.0,
        catalog: Sequence[ManagedService] = CATALOG,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._manager = manager
        self._audit = audit
        self._clock = clock
        self._cache = cache
        self.enabled = enabled
        self._cooldown = cooldown_seconds
        self._catalog = {s.key: s for s in catalog}
        self._now = monotonic
        self._last_restart: dict[str, float] = {}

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

    async def restart(self, key: str, principal: Principal, ip: str | None) -> ManagedService:
        if not self.enabled:
            raise PermissionDeniedError("Ações de reinício estão desativadas na configuração ([actions]).")
        service = self._catalog.get(key)
        if service is None:
            raise NotFoundError(f"Serviço '{key}' não está na lista do Charles.")
        if principal.kind == "token" and not service.allow_token:
            raise PermissionDeniedError(f"'{service.label}' só pode ser reiniciado por uma pessoa, no painel.")
        now = self._now()
        last = self._last_restart.get(key)
        if last is not None and now - last < self._cooldown:
            raise RateLimitedError(
                f"'{service.label}' foi reiniciado há pouco. Aguarde um minuto.", int(self._cooldown - (now - last))
            )
        self._last_restart[key] = now
        self._audit.record("service_restart", self._clock.now(), ip, f"{service.unit} por {principal.subject}")
        self._cache.invalidate("services")
        await self._manager.restart(service.unit)
        return service
