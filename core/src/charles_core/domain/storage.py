from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum


@dataclass(frozen=True, slots=True)
class Volume:
    name: str
    node: str
    mountpoint: str
    size_bytes: float | None
    available_bytes: float | None

    @property
    def used_percent(self) -> float | None:
        if not self.size_bytes or self.available_bytes is None:
            return None
        return max(0.0, min(100.0, 100.0 * (1 - self.available_bytes / self.size_bytes)))


class BackupState(StrEnum):
    OK = "ok"
    STALE = "stale"
    FAILED = "failed"
    PARTIAL = "partial"  # gravou, mas faltou algo obrigatório (ex.: o banco do Core)
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class BackupStatus:
    last_success_at: datetime | None  # último backup COMPLETO
    last_run_ok: bool | None  # a última execução foi completa?
    last_run_partial: bool | None = None  # a última execução foi parcial? (métrica nova; None = antiga)

    def state(self, now: datetime, max_age: timedelta = timedelta(hours=36)) -> BackupState:
        if self.last_run_partial:
            return BackupState.PARTIAL
        if self.last_run_ok is False:
            return BackupState.FAILED
        if self.last_success_at is None:
            return BackupState.UNKNOWN
        if now - self.last_success_at > max_age:
            return BackupState.STALE
        return BackupState.OK


@dataclass(frozen=True, slots=True)
class StorageSummary:
    generated_at: datetime
    volumes: tuple[Volume, ...]
    backup: BackupStatus
    drive_configured: bool
    failed_sources: tuple[str, ...] = field(default_factory=tuple)
