from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence

from ..domain.storage import BackupStatus, RepoActivity, StorageSummary, Volume
from .cache import AsyncTTLCache
from .ports import Clock, GitService, MetricsSource, VolumeSpec

log = logging.getLogger(__name__)


async def _no_repos() -> list[RepoActivity]:
    return []


class StorageService:
    def __init__(
        self,
        metrics: MetricsSource,
        git: GitService | None,
        volumes: Sequence[VolumeSpec],
        drive_configured: bool,
        clock: Clock,
        cache: AsyncTTLCache,
        ttl: float = 30.0,
    ) -> None:
        self._metrics = metrics
        self._git = git
        self._volumes = tuple(volumes)
        self._drive_configured = drive_configured
        self._clock = clock
        self._cache = cache
        self._ttl = ttl

    async def summary(self) -> StorageSummary:
        return await self._cache.get_or_load("storage", self._load, self._ttl)

    async def _load(self) -> StorageSummary:
        repos_coro = self._git.recent_activity(6) if self._git else _no_repos()
        vol_r, repo_r, backup_r = await asyncio.gather(
            self._metrics.volumes(self._volumes),
            repos_coro,
            self._metrics.backup_status(),
            return_exceptions=True,
        )
        failed: list[str] = []
        volumes: list[Volume] = []
        repos: list[RepoActivity] = []
        backup = BackupStatus(last_success_at=None, last_run_ok=None)
        if isinstance(vol_r, BaseException):
            failed.append("prometheus")
        else:
            volumes = vol_r
        if isinstance(repo_r, BaseException):
            log.warning("gitea indisponível", extra={"error": str(repo_r)})
            failed.append("gitea")
        else:
            repos = repo_r
        if isinstance(backup_r, BaseException):
            if "prometheus" not in failed:
                failed.append("prometheus")
        else:
            backup = backup_r
        return StorageSummary(
            generated_at=self._clock.now(),
            volumes=tuple(volumes),
            repositories=tuple(repos),
            backup=backup,
            drive_configured=self._drive_configured,
            failed_sources=tuple(failed),
        )
