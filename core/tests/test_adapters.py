from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from charles_core.config import ConfigError, SecretStore, load_settings
from charles_core.domain.errors import UpstreamUnavailableError
from charles_core.domain.monitoring import AlertSeverity, NodeInfo
from charles_core.infrastructure.gitea import GiteaClient
from charles_core.infrastructure.prometheus import NODE_QUERIES, PrometheusClient, PrometheusMetricsSource

NODES = [NodeInfo("backend", "Pi Backend", "backend"), NodeInfo("storage", "Mini PC", "storage")]


def vector(*items: tuple[dict[str, str], str]) -> dict[str, Any]:
    return {
        "status": "success",
        "data": {"resultType": "vector", "result": [{"metric": m, "value": [0, v]} for m, v in items]},
    }


def prom_transport(answers: dict[str, Any], fail: set[str] | None = None) -> httpx.MockTransport:
    by_query = {NODE_QUERIES[k]: v for k, v in answers.items()}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/alerts":
            alerts = [
                {
                    "state": "firing",
                    "labels": {"alertname": "NodeDown", "severity": "critical", "node": "storage"},
                    "annotations": {"summary": "storage fora do ar"},
                    "activeAt": "2026-01-01T10:00:00Z",
                },
                {"state": "pending", "labels": {"alertname": "X"}, "annotations": {}},
            ]
            return httpx.Response(200, json={"status": "success", "data": {"alerts": alerts}})
        query = request.url.params["query"]
        for key in fail or set():
            if NODE_QUERIES[key] == query:
                return httpx.Response(503)
        return httpx.Response(200, json=by_query.get(query, vector()))

    return httpx.MockTransport(handler)


async def test_node_metrics_mapping_and_nan_filtering() -> None:
    answers = {
        "up": vector(({"node": "backend"}, "1"), ({"node": "storage"}, "0")),
        "cpu": vector(({"node": "backend"}, "12.5")),
        "temp": vector(({"node": "backend"}, "NaN")),
        "uv_now": vector(({"node": "backend"}, "1")),
        "upgrades": vector(({"node": "backend"}, "4")),
    }
    async with httpx.AsyncClient(transport=prom_transport(answers), base_url="http://prom") as http:
        source = PrometheusMetricsSource(PrometheusClient(http, "http://prom"))
        metrics = await source.node_metrics(NODES)
    assert metrics["backend"].online is True and metrics["storage"].online is False
    assert metrics["backend"].cpu_percent == 12.5
    assert metrics["backend"].temperature_celsius is None  # NaN vira "sem dado"
    assert metrics["backend"].under_voltage_now is True and metrics["backend"].upgrades_pending == 4


async def test_secondary_metric_failure_is_tolerated_but_up_is_not() -> None:
    answers = {"up": vector(({"node": "backend"}, "1"))}
    async with httpx.AsyncClient(transport=prom_transport(answers, fail={"cpu"})) as http:
        source = PrometheusMetricsSource(PrometheusClient(http, "http://prom"))
        assert (await source.node_metrics(NODES))["backend"].cpu_percent is None
    async with httpx.AsyncClient(transport=prom_transport(answers, fail={"up"})) as http:
        source = PrometheusMetricsSource(PrometheusClient(http, "http://prom"))
        with pytest.raises(UpstreamUnavailableError):
            await source.node_metrics(NODES)


async def test_only_firing_alerts() -> None:
    async with httpx.AsyncClient(transport=prom_transport({})) as http:
        alerts = await PrometheusMetricsSource(PrometheusClient(http, "http://prom")).active_alerts()
    assert len(alerts) == 1
    assert alerts[0].severity is AlertSeverity.CRITICAL and alerts[0].node == "storage"


async def test_unreachable_prometheus() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("recusado")

    async with httpx.AsyncClient(transport=httpx.MockTransport(boom)) as http:
        with pytest.raises(UpstreamUnavailableError, match="sem conexão"):
            await PrometheusClient(http, "http://prom").query("up")


async def test_gitea_recent_activity() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/repos/search":
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "data": [
                        {"full_name": "daniel/charles-v1", "private": True, "updated_at": "2026-01-01T10:00:00Z"},
                        {"full_name": 123},
                    ],
                },
            )
        return httpx.Response(
            200, json=[{"commit": {"message": "Primeira linha\n\ncorpo", "author": {"date": "2026-01-01T09:00:00Z"}}}]
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        repos = await GiteaClient(http, "https://git.lan").recent_activity(5)
    assert len(repos) == 1 and repos[0].last_commit_message == "Primeira linha"


def test_config_errors_are_readable(tmp_path: Path) -> None:
    path = tmp_path / "core.toml"
    path.write_text('[server]\nport = 99999\n[[nodes]]\nname = "Backend!"\nlabel = "x"\nrole = "backend"\n')
    with pytest.raises(ConfigError) as err:
        load_settings(path)
    assert "server.port" in str(err.value) and "nodes.0.name" in str(err.value)


def test_config_requires_prometheus_outside_demo(tmp_path: Path) -> None:
    path = tmp_path / "core.toml"
    path.write_text('[[nodes]]\nname = "backend"\nlabel = "x"\nrole = "backend"\n')
    with pytest.raises(ConfigError, match="prometheus"):
        load_settings(path)


def test_example_configs_are_valid() -> None:
    root = Path(__file__).resolve().parents[2]
    for path in [root / "core/config/core.demo.toml", root / "deploy/backend/core.toml.example"]:
        if path.exists():
            load_settings(path)


def test_secret_store_blocks_path_traversal(tmp_path: Path) -> None:
    (tmp_path / "gitea-token").write_text(" abc \n")
    store = SecretStore(tmp_path)
    assert store.read("gitea-token") == "abc"
    for bad in ["../etc/passwd", "a/b", "", "UPPER"]:
        with pytest.raises(ConfigError):
            store.read(bad)
    with pytest.raises(ConfigError, match="não encontrado"):
        store.read("inexistente")


def test_cli_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    import io

    from charles_core.cli import main

    config = tmp_path / "core.toml"
    config.write_text(
        f'demo = {{ enabled = true }}\nsecrets_dir = "{tmp_path}"\n[database]\npath = "{tmp_path / "c.db"}"\n'
        '[[nodes]]\nname = "backend"\nlabel = "Pi"\nrole = "backend"\n'
    )
    monkeypatch.setattr("sys.stdin", io.StringIO("uma-senha-bem-grande\n"))
    assert main(["--config", str(config), "user-create", "daniel", "--password-stdin"]) == 0
    assert main(["--config", str(config), "token-create", "mcp", "--scopes", "status:read", "--raw"]) == 0
    token = capsys.readouterr().out.strip().splitlines()[-1]
    assert token.startswith("chk_")
    assert main(["--config", str(config), "token-create", "x", "--scopes", "terminal"]) == 1
    assert main(["--config", str(config), "backup-db", str(tmp_path / "bk")]) == 0
    assert len(list((tmp_path / "bk").glob("charles-*.db"))) == 1
    assert (tmp_path / "c.db").stat().st_mode & 0o077 == 0  # banco sem permissão para outros usuários
    assert json.dumps({"ok": True})
