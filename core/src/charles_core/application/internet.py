"""Caso de uso: "a internet está boa?" — diagnóstico agora + quedas e latência da janela."""

from __future__ import annotations

from ..domain.errors import UpstreamUnavailableError, ValidationFailedError
from ..domain.internet import (
    INTERNET_WINDOWS_HOURS,
    Diagnosis,
    InternetReport,
    InternetSeries,
    ProbeReading,
    Verdict,
    diagnose,
    summarize_uptime,
    uptime_step,
)
from .cache import AsyncTTLCache
from .ports import Clock, ConnectivitySource

READINGS_TTL = 15.0  # o blackbox mede a cada 30 s
SERIES_TTL = 60.0


class InternetMonitor:
    def __init__(self, source: ConnectivitySource, clock: Clock, cache: AsyncTTLCache) -> None:
        self._source = source
        self._clock = clock
        self._cache = cache

    async def _readings(self) -> tuple[ProbeReading, ...] | None:
        try:
            return tuple(await self._source.probe_readings())
        except UpstreamUnavailableError:
            return None  # "sem dados" também fica em cache: não martela um Prometheus fora do ar

    async def _series(self, hours: int) -> InternetSeries:
        try:
            return await self._source.internet_series(hours)
        except UpstreamUnavailableError:
            return InternetSeries((), uptime_step(hours), ())

    async def report(self, hours: int = 24) -> InternetReport:
        if hours not in INTERNET_WINDOWS_HOURS:
            raise ValidationFailedError("Janela inválida: use 24 (hoje) ou 168 (semana).")
        readings = await self._cache.get_or_load("internet:now", self._readings, READINGS_TTL)
        series = await self._cache.get_or_load(f"internet:{hours}", lambda: self._series(hours), SERIES_TTL)
        if readings is None:
            diagnosis = Diagnosis(
                Verdict.UNKNOWN, "Sem dados", "O Prometheus não respondeu; o estado da internet é desconhecido."
            )
        else:
            diagnosis = diagnose(readings)
        return InternetReport(
            diagnosis=diagnosis,
            probes=readings or (),
            hours=hours,
            uptime=summarize_uptime(series.up, series.up_step_seconds),
            latency=series.latency,
            measured_at=self._clock.now(),
        )
