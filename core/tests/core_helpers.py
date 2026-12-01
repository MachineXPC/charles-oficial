"""Utilitários compartilhados pelos testes do Core (nome único para não colidir no monorepo)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from charles_core.config import Settings
from charles_core.infrastructure.security import Argon2Hasher

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = REPO_ROOT / "web"
ORIGIN = "https://testserver"


class FakeClock:
    def __init__(self, start: datetime | None = None) -> None:
        self.t = start or datetime(2026, 1, 1, 12, 0, tzinfo=UTC)

    def now(self) -> datetime:
        return self.t

    def advance(self, **delta: float) -> None:
        self.t += timedelta(**delta)

    def monotonic(self) -> float:
        return self.t.timestamp()


def fast_hasher() -> Argon2Hasher:
    return Argon2Hasher(memory_kib=1024, time_cost=1, parallelism=1)


def _merge(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def make_settings(tmp_path: Path, **overrides: Any) -> Settings:
    data: dict[str, Any] = {
        "demo": {"enabled": True, "simulate_agents": False},
        "secrets_dir": str(tmp_path / "credentials"),
        "server": {"allowed_origins": [ORIGIN], "secure_cookies": True, "web_dir": str(WEB_DIR)},
        "database": {"path": str(tmp_path / "charles.db")},
        "nodes": [
            {"name": "backend", "label": "Pi Backend", "role": "backend"},
            {"name": "display", "label": "Pi Display", "role": "display"},
            {"name": "storage", "label": "Storage", "role": "storage"},
        ],
        "volumes": [{"name": "Dados", "node": "storage", "mountpoint": "/srv/data"}],
    }
    return Settings.model_validate(_merge(data, overrides))


def login(client: Any, kiosk: bool = False) -> None:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": "daniel", "password": "senha-muito-segura", "kiosk": kiosk},
        headers={"Origin": ORIGIN},
    )
    assert resp.status_code == 200, resp.text
