"""Fontes que existem mas ainda não podem ser usadas (ex.: sem nó de storage, certificado ou
segredo ainda não instalado). Em vez de o Core não subir, cada consulta responde "indisponível"
com o MOTIVO, e o painel mostra "sem dados" + o motivo. Nada é inventado."""

from __future__ import annotations

from collections.abc import Sequence
from typing import NoReturn

from ..application.ports import VolumeSpec
from ..domain.errors import UpstreamUnavailableError
from ..domain.internet import InternetSeries, ProbeReading
from ..domain.monitoring import Alert, NodeHistory, NodeInfo, NodeMetrics
from ..domain.storage import BackupStatus, Volume


class UnavailablePrometheus:
    """MetricsSource + ConnectivitySource que sempre respondem "indisponível: <motivo>"."""

    def __init__(self, reason: str) -> None:
        self.reason = reason

    def _fail(self) -> NoReturn:
        raise UpstreamUnavailableError("prometheus", self.reason)

    async def node_metrics(self, nodes: Sequence[NodeInfo]) -> dict[str, NodeMetrics]:
        self._fail()

    async def active_alerts(self) -> list[Alert]:
        self._fail()

    async def volumes(self, specs: Sequence[VolumeSpec]) -> list[Volume]:
        self._fail()

    async def backup_status(self) -> BackupStatus:
        self._fail()

    async def node_history(self, node: str, hours: int) -> NodeHistory:
        self._fail()

    async def probe_readings(self) -> list[ProbeReading]:
        self._fail()

    async def internet_series(self, hours: int) -> InternetSeries:
        self._fail()
