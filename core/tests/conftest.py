from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from core_helpers import ORIGIN, FakeClock, fast_hasher, make_settings

from charles_core import bootstrap
from charles_core.application.auth import AuthService, AuthSettings
from charles_core.application.ratelimit import FailureLimiter
from charles_core.config import Settings
from charles_core.infrastructure.db import Database
from charles_core.infrastructure.repositories import (
    SqliteAuditLog,
    SqliteSessionRepository,
    SqliteTokenRepository,
    SqliteTotpChallengeStore,
    SqliteUserRepository,
)
from charles_core.infrastructure.security import Totp


@pytest.fixture(autouse=True)
def _fast_argon2(monkeypatch: pytest.MonkeyPatch) -> None:
    # Hash leve nos testes (o de produção leva ~0,1 s por chamada).
    monkeypatch.setattr(bootstrap, "Argon2Hasher", fast_hasher)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def db(tmp_path: Path) -> Database:
    database = Database(tmp_path / "charles.db")
    database.initialize()
    return database


@pytest.fixture
def auth(db: Database, clock: FakeClock) -> AuthService:
    return AuthService(
        users=SqliteUserRepository(db),
        sessions=SqliteSessionRepository(db),
        tokens=SqliteTokenRepository(db),
        hasher=fast_hasher(),
        otp=Totp(),
        audit=SqliteAuditLog(db),
        clock=clock,
        limiter=FailureLimiter(5, 30, 900, monotonic=clock.monotonic),
        challenges=SqliteTotpChallengeStore(db),
        settings=AuthSettings(),
    )


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path)


@pytest.fixture
def client(settings: Settings) -> Iterator[Any]:
    from fastapi.testclient import TestClient

    from charles_core.api.app import create_app

    container = bootstrap.build_container(settings)
    container.auth.create_user("daniel", "senha-muito-segura")
    with TestClient(create_app(container), base_url=ORIGIN) as test_client:
        test_client.container = container  # type: ignore[attr-defined]
        yield test_client
