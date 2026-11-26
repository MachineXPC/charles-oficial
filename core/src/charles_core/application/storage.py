from __future__ import annotations

import asyncio
from collections.abc import Sequence

from ..domain.storage import BackupStatus, StorageSummary, Volume
from .cache import AsyncTTLCache
from .ports import Clock, MetricsSource, VolumeSpec


class StorageService:
    def __init__(
        self,
        metrics: MetricsSource,
        volumes: Sequence[VolumeSpec],
        drive_configured: bool,
        clock: Clock,
        cache: AsyncTTLCache,
        ttl: float = 30.0,
    ) -> None:
        self._metrics = metrics
        self._volumes = tuple(volumes)
        self._drive_configured = drive_configured
        self._clock = clock
        self._cache = cache
        self._ttl = ttl

    async def summary(self) -> StorageSummary:
        return await self._cache.get_or_load("storage", self._load, self._ttl)

    async def _load(self) -> StorageSummary:
        vol_r, backup_r = await asyncio.gather(
            self._metrics.volumes(self._volumes),
            self._metrics.backup_status(),
            return_exceptions=True,
        )
        failed: list[str] = []
        volumes: list[Volume] = []
        backup = BackupStatus(last_success_at=None, last_run_ok=None)
        if isinstance(vol_r, BaseException):
            failed.append("prometheus")
        else:
            volumes = vol_r
        if isinstance(backup_r, BaseException):
            if "prometheus" not in failed:
                failed.append("prometheus")
        else:
            backup = backup_r
        return StorageSummary(
            generated_at=self._clock.now(),
            volumes=tuple(volumes),
            backup=backup,
            drive_configured=self._drive_configured,
            failed_sources=tuple(failed),
        )
