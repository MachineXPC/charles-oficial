"""O Core sobe mesmo sem o nó de storage (só os 2 Pis) ou antes de instalar segredos/certificados
dos outros nós — e mostra o MOTIVO no painel em vez de cair com traceback."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from charles_core import bootstrap
from charles_core.config import Settings
from charles_core.domain.errors import UpstreamUnavailableError
from charles_core.infrastructure.security import Argon2Hasher

KEY = "k" * 64


def settings(tmp_path: Path, **extra: Any) -> Settings:
    creds = tmp_path / "creds"
    creds.mkdir(exist_ok=True)
    (creds / "agent-key-backend").write_text(KEY)
    return Settings.model_validate(
        {
            "secrets_dir": str(creds),
            "database": {"path": str(tmp_path / "c.db")},
            "server": {"web_dir": str(tmp_path)},
            "nodes": [
                {
                    "name": "backend",
                    "label": "Pi Backend",
                    "role": "backend",
                    "agent_url": "http://127.0.0.1:9",
                    "agent_key_secret": "agent-key-backend",
                },
                {
                    "name": "display",
                    "label": "Pi Display",
                    "role": "display",
                    "agent_url": "http://127.0.0.1:9",
                    "agent_key_secret": "agent-key-display",
                },
            ],
            **extra,
        }
    )


@pytest.fixture(autouse=True)
def fast_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bootstrap, "Argon2Hasher", lambda: Argon2Hasher(memory_kib=1024))


async def overview_sources(container: bootstrap.Container) -> dict[str, str]:
    overview = await container.monitoring.overview()
    await container.aclose()
    return {s.name: s.detail for s in overview.sources if not s.ok}


async def test_two_pis_without_storage_node(tmp_path: Path) -> None:
    container = bootstrap.build_container(settings(tmp_path))
    sources = await overview_sources(container)
    assert "não configurado" in sources["prometheus"]


@pytest.mark.parametrize(
    ("prometheus", "reason"),
    [
        ({"ca_file": "/nao/existe/storage-root.crt"}, "certificado do storage ainda não instalado"),
        ({"password_secret": "prometheus-password"}, "senha do Prometheus ainda não instalada"),
    ],
)
async def test_storage_not_installed_yet(tmp_path: Path, prometheus: dict[str, str], reason: str) -> None:
    prom = {"url": "https://storage.lan/prometheus", "username": "charles-core", **prometheus}
    container = bootstrap.build_container(settings(tmp_path, prometheus=prom))
    sources = await overview_sources(container)
    assert reason in sources["prometheus"]


async def test_missing_agent_key_marks_only_that_node(tmp_path: Path) -> None:
    container = bootstrap.build_container(settings(tmp_path))
    snapshots = container.network
    picture = await snapshots.picture()
    await container.aclose()
    assert "display" in picture.failed_nodes


async def test_missing_agent_key_reason_is_explicit(tmp_path: Path) -> None:
    from charles_core.infrastructure.agents import HttpAgentGateway

    gateway = HttpAgentGateway(None, [], unavailable={"display": "chave do agente ainda não instalada"})  # type: ignore[arg-type]
    assert list(gateway.nodes()) == ["display"]
    with pytest.raises(UpstreamUnavailableError, match="chave do agente"):
        await gateway.snapshot("display")


async def test_notifications_skip_alerts_without_prometheus(tmp_path: Path) -> None:
    secrets = tmp_path / "creds"
    secrets.mkdir()
    (secrets / "telegram-bot-token").write_text("123456789:AAH-segredo_de_teste_0123456789abcdef")
    s = settings(tmp_path, telegram={"chat_id": 1, "daily_summary": ""})
    container = bootstrap.build_container(s)
    assert container.notifications is not None
    # Sem Prometheus: nenhum aviso "Prometheus fora do ar" (ele não existe), e nenhuma exceção.
    assert await container.notifications._alert_lines(container.notifications._clock.now(), None) == []  # type: ignore[arg-type]
    await container.aclose()
