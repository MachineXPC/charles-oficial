"""TOTP sob concorrência: um desafio e um código só podem abrir UMA sessão.

O verificador "lento" imita um Raspberry Pi ocupado: alarga a janela entre "li o desafio" e
"consumi o desafio", que é exatamente onde mora a corrida."""

from __future__ import annotations

import threading
import time
from datetime import datetime
from typing import Any

import pytest
from core_helpers import FakeClock

from charles_core.application.auth import TOTP_MAX_ATTEMPTS, AuthService
from charles_core.domain.errors import AuthenticationFailedError, RateLimitedError
from charles_core.infrastructure.security import Totp

PASSWORD = "senha-muito-segura"
IP = "192.168.1.50"


class SlowTotp(Totp):
    def verify(self, secret: str, code: str, at: datetime, last_counter: int | None) -> int | None:
        time.sleep(0.05)
        return super().verify(secret, code, at, last_counter)


def enable_totp(auth: AuthService, clock: FakeClock) -> str:
    auth.create_user("daniel", PASSWORD)
    enrollment = auth.begin_totp("daniel")
    clock.advance(seconds=31)
    auth.confirm_totp(
        "daniel", enrollment.secret, Totp().code_at(enrollment.secret, int(clock.now().timestamp()) // 30)
    )
    clock.advance(seconds=31)
    auth._otp = SlowTotp()
    return enrollment.secret


def current_code(secret: str, clock: FakeClock) -> str:
    return Totp().code_at(secret, int(clock.now().timestamp()) // 30)


def race(n: int, fn: Any) -> list[object]:
    """Roda fn(i) em n threads que partem juntas; devolve resultado ou exceção de cada uma."""
    barrier = threading.Barrier(n)
    results: list[object] = [None] * n

    def worker(i: int) -> None:
        barrier.wait()
        try:
            results[i] = fn(i)
        except Exception as exc:
            results[i] = exc

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    return results


def sessions(results: list[object]) -> int:
    return sum(1 for r in results if not isinstance(r, Exception))


def test_same_challenge_concurrently_opens_one_session(auth: AuthService, clock: FakeClock) -> None:
    secret = enable_totp(auth, clock)
    challenge = auth.login("daniel", PASSWORD, IP, "", kiosk=False).totp_challenge
    assert challenge
    code = current_code(secret, clock)
    results = race(6, lambda _: auth.complete_totp(challenge, code, IP, ""))
    assert sessions(results) == 1, results
    assert all(isinstance(r, AuthenticationFailedError) for r in results if isinstance(r, Exception))


def test_same_code_on_two_challenges_concurrently_opens_one_session(auth: AuthService, clock: FakeClock) -> None:
    secret = enable_totp(auth, clock)
    challenges = [auth.login("daniel", PASSWORD, IP, "", kiosk=False).totp_challenge for _ in range(4)]
    code = current_code(secret, clock)
    results = race(4, lambda i: auth.complete_totp(challenges[i], code, IP, ""))
    assert sessions(results) == 1, results


def test_concurrent_wrong_codes_count_each_attempt_once(auth: AuthService, clock: FakeClock) -> None:
    secret = enable_totp(auth, clock)
    challenge = auth.login("daniel", PASSWORD, IP, "", kiosk=False).totp_challenge
    assert challenge
    # Duas erradas ao mesmo tempo contam como 2 (não 1, nem "todas"): ainda sobra 1 tentativa.
    assert TOTP_MAX_ATTEMPTS == 3
    race(2, lambda _: auth.complete_totp(challenge, "000000", IP, ""))
    issued = auth.complete_totp(challenge, current_code(secret, clock), IP, "")
    assert issued.token


def test_attempt_limit_then_normal_login(auth: AuthService, clock: FakeClock) -> None:
    secret = enable_totp(auth, clock)
    challenge = auth.login("daniel", PASSWORD, IP, "", kiosk=False).totp_challenge
    assert challenge
    for _ in range(TOTP_MAX_ATTEMPTS):
        with pytest.raises(AuthenticationFailedError):
            auth.complete_totp(challenge, "000000", IP, "")
    with pytest.raises(AuthenticationFailedError):  # desafio destruído no limite
        auth.complete_totp(challenge, current_code(secret, clock), IP, "")
    # Um login novo, com o código certo, funciona (o limitador por IP ainda não estourou: 4 < 5).
    fresh = auth.login("daniel", PASSWORD, IP, "", kiosk=False).totp_challenge
    assert fresh
    assert auth.complete_totp(fresh, current_code(secret, clock), IP, "").token


def test_expired_challenge_is_rejected(auth: AuthService, clock: FakeClock) -> None:
    secret = enable_totp(auth, clock)
    challenge = auth.login("daniel", PASSWORD, IP, "", kiosk=False).totp_challenge
    assert challenge
    clock.advance(minutes=6)
    with pytest.raises(AuthenticationFailedError, match="expirado"):
        auth.complete_totp(challenge, current_code(secret, clock), IP, "")


def test_used_code_cannot_be_reused_later(auth: AuthService, clock: FakeClock) -> None:
    secret = enable_totp(auth, clock)
    first = auth.login("daniel", PASSWORD, IP, "", kiosk=False).totp_challenge
    assert first
    code = current_code(secret, clock)
    auth.complete_totp(first, code, IP, "")
    second = auth.login("daniel", PASSWORD, IP, "", kiosk=False).totp_challenge
    assert second
    with pytest.raises(AuthenticationFailedError):
        auth.complete_totp(second, code, IP, "")


def test_rate_limit_still_applies(auth: AuthService, clock: FakeClock) -> None:
    enable_totp(auth, clock)
    failures = 0
    with pytest.raises(RateLimitedError):
        for _ in range(10):
            challenge = auth.login("daniel", PASSWORD, IP, "", kiosk=False).totp_challenge
            assert challenge
            try:
                auth.complete_totp(challenge, "000000", IP, "")
            except AuthenticationFailedError:
                failures += 1
    assert failures == 5  # limite por IP do fixture (5 falhas)


def test_two_workers_share_challenges_through_the_database(auth: AuthService, clock: FakeClock) -> None:
    """Dois "workers" (duas instâncias, cada uma com seu estado em memória) sobre o mesmo banco:
    o desafio criado num é visto pelo outro, e mesmo assim só uma sessão é aberta."""
    from charles_core.application.ratelimit import FailureLimiter
    from charles_core.infrastructure.security import Argon2Hasher

    secret = enable_totp(auth, clock)
    other = AuthService(
        users=auth._users,
        sessions=auth._sessions,
        tokens=auth._tokens,
        hasher=Argon2Hasher(memory_kib=1024),
        otp=SlowTotp(),
        audit=auth._audit,
        clock=clock,
        limiter=FailureLimiter(5, 30, 900, monotonic=clock.monotonic),
        challenges=auth._challenges,
    )
    challenge = auth.login("daniel", PASSWORD, IP, "", kiosk=False).totp_challenge
    assert challenge
    code = current_code(secret, clock)
    workers = [auth, other]
    results = race(2, lambda i: workers[i].complete_totp(challenge, code, IP, ""))
    assert sessions(results) == 1, results
