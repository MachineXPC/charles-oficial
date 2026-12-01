"""Histórico por nó: consulta por intervalo no Prometheus e rota da API."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from core_helpers import login

from charles_core.domain.monitoring import history_step
from charles_core.infrastructure.prometheus import PrometheusClient, PrometheusMetricsSource


def test_step_keeps_about_180_points() -> None:
    assert history_step(24) == 480
    assert history_step(168) == 3360
    assert history_step(1) == 60


async def test_query_range_parsing_and_partial_failure() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        query = request.url.params["query"]
        seen.append(query)
        if "node_thermal_zone_temp" in query:
            return httpx.Response(503)
        values = [[1_700_000_000, "10.5"], [1_700_000_480, "NaN"], [1_700_000_960, "12"]]
        return httpx.Response(
            200,
            json={"status": "success", "data": {"resultType": "matrix", "result": [{"metric": {}, "values": values}]}},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        history = await PrometheusMetricsSource(PrometheusClient(http, "http://prom")).node_history("backend", 24)
    assert [v for _, v in history.series["cpu"]] == [10.5, 12.0]  # NaN descartado
    assert history.series["temperature"] == ()  # falha numa série não derruba as outras
    assert all('node="backend"' in q for q in seen)


async def test_node_name_is_validated_before_promql() -> None:
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500))) as http:
        source = PrometheusMetricsSource(PrometheusClient(http, "http://prom"))
        with pytest.raises(ValueError, match="inválido"):
            await source.node_history('backend"} or vector(1) #', 24)


def test_history_api(client: Any) -> None:
    login(client)
    data = client.get("/api/v1/nodes/display/history", params={"hours": 24}).json()
    assert data["label"] == "Pi Display" and data["step_seconds"] == 480
    assert set(data["series"]) == {"cpu", "memory", "temperature", "rx", "tx"}
    assert 170 <= len(data["series"]["cpu"]) <= 190
    assert client.get("/api/v1/nodes/nao-existe/history").status_code == 404
    assert client.get("/api/v1/nodes/display/history", params={"hours": 5}).status_code == 422
    assert client.get('/api/v1/nodes/display"}/history').status_code == 422
