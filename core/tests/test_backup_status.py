"""Estado do backup no Core: completo, parcial, falha, atrasado, e métricas de script antigo."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx

from charles_core.domain.storage import BackupState, BackupStatus
from charles_core.infrastructure.prometheus import PrometheusClient, PrometheusMetricsSource

NOW = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)


def test_states() -> None:
    recent = NOW - timedelta(hours=8)
    assert BackupStatus(recent, True, False).state(NOW) is BackupState.OK
    assert BackupStatus(recent, False, True).state(NOW) is BackupState.PARTIAL
    assert BackupStatus(recent, False, False).state(NOW) is BackupState.FAILED
    assert BackupStatus(recent, False, None).state(NOW) is BackupState.FAILED  # script antigo
    assert BackupStatus(NOW - timedelta(hours=40), True, False).state(NOW) is BackupState.STALE
    assert BackupStatus(None, None, None).state(NOW) is BackupState.UNKNOWN


async def test_prometheus_reads_partial_metric() -> None:
    values = {
        "max(charles_backup_last_success_timestamp_seconds)": 1_700_000_000,
        "max(charles_backup_last_run_success)": 0,
        "max(charles_backup_last_run_partial)": 1,
    }

    def handler(request: httpx.Request) -> httpx.Response:
        value = values[request.url.params["query"]]
        result = [{"metric": {}, "value": [1_700_000_000, str(value)]}]
        return httpx.Response(200, json={"status": "success", "data": {"resultType": "vector", "result": result}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        status = await PrometheusMetricsSource(PrometheusClient(http, "http://prom")).backup_status()
    assert status.last_run_partial is True and status.last_run_ok is False
    assert status.state(datetime.fromtimestamp(1_700_000_000, UTC)) is BackupState.PARTIAL


async def test_old_script_without_partial_metric() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        q = request.url.params["query"]
        result = [] if "partial" in q else [{"metric": {}, "value": [1, "0"]}]
        return httpx.Response(200, json={"status": "success", "data": {"resultType": "vector", "result": result}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        status = await PrometheusMetricsSource(PrometheusClient(http, "http://prom")).backup_status()
    assert status.last_run_partial is None and status.state(NOW) is BackupState.FAILED
