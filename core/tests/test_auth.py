from __future__ import annotations

from datetime import UTC, datetime

import pytest
from core_helpers import FakeClock

from charles_core.application.auth import AuthService
from charles_core.application.tokens import hash_token
from charles_core.domain.auth import LOCKED_SCOPES, Scope
from charles_core.domain.errors import (
    AuthenticationFailedError,
    NotFoundError,
    RateLimitedError,
    ValidationFailedError,
)
from charles_core.infrastructure.security import Argon2Hasher, Totp

PASSWORD = "senha-muito-segura"
IP = "192.168.1.50"


@pytest.fixture
def user_auth(auth: AuthService) -> AuthService:
    auth.create_user("daniel", PASSWORD)
    return auth


class TestPrimitives:
    def test_totp_rfc6238_vector(self) -> None:
        # RFC 6238, apêndice B: segredo ASCII "12345678901234567890", T=59 s → 94287082 (8 dígitos).
        secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        assert Totp(digits=8).code_at(secret, 59 // 30) == "94287082"
        assert Totp().code_at(secret, 59 // 30) == "287082"

    def test_totp_rejects_reuse_and_bad_format(self) -> None:
        totp = Totp()
        secret = totp.new_secret()
        at = datetime(2026, 1, 1, tzinfo=UTC)
        code = totp.code_at(secret, int(at.timestamp()) // 30)
        counter = totp.verify(secret, code, at, None)
        assert counter is not None
        assert totp.verify(secret, code, at, counter) is None
        assert totp.verify(secret, "12a456", at, None) is None

    def test_argon2(self) -> None:
        hasher = Argon2Hasher(memory_kib=1024)
        hashed = hasher.hash("abc")
        assert hashed.startswith("$argon2id$")
        assert hasher.verify(hashed, "abc") and not hasher.verify(hashed, "abd")
        assert not hasher.verify("lixo", "abc")

    def test_tokens_are_stored_hashed(self) -> None:
        assert hash_token("chk_x") != "chk_x" and len(hash_token("chk_x")) == 64


class TestLogin:
    def test_success_opens_session(self, user_auth: AuthService) -> None:
        outcome = user_auth.login("Daniel", PASSWORD, IP, "pytest", kiosk=False)
        assert outcome.session is not None and outcome.totp_challenge is None
        principal = user_auth.authenticate_session(outcome.session.token)
        assert principal.has(Scope.TERMINAL) and not principal.locked

    def test_wrong_password_and_unknown_user_look_identical(self, user_auth: AuthService) -> None:
        with pytest.raises(AuthenticationFailedError) as wrong:
            user_auth.login("daniel", "errada", IP, "", kiosk=False)
        with pytest.raises(AuthenticationFailedError) as unknown:
            user_auth.login("ninguem", "errada", IP, "", kiosk=False)
        assert str(wrong.value) == str(unknown.value)

    def test_rate_limit_per_ip(self, user_auth: AuthService) -> None:
        for _ in range(5):
            with pytest.raises(AuthenticationFailedError):
                user_auth.login("daniel", "errada", IP, "", kiosk=False)
        with pytest.raises(RateLimitedError):
            user_auth.login("daniel", PASSWORD, IP, "", kiosk=False)  # mesmo com a senha certa
        assert user_auth.login("daniel", PASSWORD, "192.168.1.51", "", kiosk=False).session

    def test_rate_limit_expires(self, user_auth: AuthService, clock: FakeClock) -> None:
        for _ in range(5):
            with pytest.raises(AuthenticationFailedError):
                user_auth.login("daniel", "errada", IP, "", kiosk=False)
        clock.advance(minutes=16)
        assert user_auth.login("daniel", PASSWORD, IP, "", kiosk=False).session

    def test_expired_session_is_rejected(self, user_auth: AuthService, clock: FakeClock) -> None:
        issued = user_auth.login("daniel", PASSWORD, IP, "", kiosk=False).session
        assert issued is not None
        clock.advance(hours=13)
        with pytest.raises(AuthenticationFailedError):
            user_auth.authenticate_session(issued.token)

    def test_kiosk_session_lives_longer(self, user_auth: AuthService, clock: FakeClock) -> None:
        issued = user_auth.login("daniel", PASSWORD, IP, "", kiosk=True).session
        assert issued is not None
        clock.advance(days=29)
        user_auth.authenticate_session(issued.token)

    def test_forged_tokens_are_rejected(self, user_auth: AuthService) -> None:
        with pytest.raises(AuthenticationFailedError):
            user_auth.authenticate_session("chs_inventado")
        with pytest.raises(AuthenticationFailedError):
            user_auth.authenticate_session("qualquer-coisa")


class TestTotpLogin:
    def _enable(self, auth: AuthService, clock: FakeClock) -> str:
        totp = Totp()
        enrollment = auth.begin_totp("daniel")
        clock.advance(seconds=31)
        auth.confirm_totp(
            "daniel", enrollment.secret, totp.code_at(enrollment.secret, int(clock.now().timestamp()) // 30)
        )
        clock.advance(seconds=31)
        return enrollment.secret

    def test_full_flow_and_replay_protection(self, user_auth: AuthService, clock: FakeClock) -> None:
        secret = self._enable(user_auth, clock)
        outcome = user_auth.login("daniel", PASSWORD, IP, "", kiosk=False)
        assert outcome.session is None and outcome.totp_challenge
        with pytest.raises(AuthenticationFailedError):
            user_auth.complete_totp(outcome.totp_challenge, "000000", IP, "")
        code = Totp().code_at(secret, int(clock.now().timestamp()) // 30)
        issued = user_auth.complete_totp(outcome.totp_challenge, code, IP, "")
        assert user_auth.authenticate_session(issued.token).has(Scope.TASKS_WRITE)

        second = user_auth.login("daniel", PASSWORD, IP, "", kiosk=False)
        assert second.totp_challenge
        with pytest.raises(AuthenticationFailedError):
            user_auth.complete_totp(second.totp_challenge, code, IP, "")  # mesmo código: replay

    def test_challenge_bound_to_ip_and_single_use(self, user_auth: AuthService, clock: FakeClock) -> None:
        secret = self._enable(user_auth, clock)
        challenge = user_auth.login("daniel", PASSWORD, IP, "", kiosk=False).totp_challenge
        assert challenge
        code = Totp().code_at(secret, int(clock.now().timestamp()) // 30)
        with pytest.raises(AuthenticationFailedError):
            user_auth.complete_totp(challenge, code, "10.9.9.9", "")
        with pytest.raises(AuthenticationFailedError):
            user_auth.complete_totp(challenge, code, IP, "")  # já foi invalidado

    def test_wrong_confirmation_does_not_enable(self, user_auth: AuthService) -> None:
        enrollment = user_auth.begin_totp("daniel")
        with pytest.raises(ValidationFailedError):
            user_auth.confirm_totp("daniel", enrollment.secret, "123456")
        assert user_auth.login("daniel", PASSWORD, IP, "", kiosk=False).session is not None


class TestLockScreen:
    def _session(self, auth: AuthService) -> tuple[str, str]:
        issued = auth.login("daniel", PASSWORD, IP, "", kiosk=True).session
        assert issued is not None
        return issued.token, issued.session.id

    def test_idle_auto_lock_limits_scopes(self, user_auth: AuthService, clock: FakeClock) -> None:
        token, _ = self._session(user_auth)
        clock.advance(minutes=11)
        principal = user_auth.authenticate_session(token)
        assert principal.locked and principal.scopes == LOCKED_SCOPES

    def test_activity_postpones_lock(self, user_auth: AuthService, clock: FakeClock) -> None:
        token, sid = self._session(user_auth)
        clock.advance(minutes=8)
        user_auth.register_activity(sid)
        clock.advance(minutes=8)
        assert not user_auth.authenticate_session(token).locked

    def test_unlock_with_pin(self, user_auth: AuthService) -> None:
        user_auth.set_pin("daniel", "402719")
        token, sid = self._session(user_auth)
        user_auth.lock(sid)
        assert user_auth.authenticate_session(token).locked
        with pytest.raises(AuthenticationFailedError):
            user_auth.unlock(sid, PASSWORD, IP)  # com PIN cadastrado, a senha não serve
        user_auth.unlock(sid, "402719", IP)
        assert not user_auth.authenticate_session(token).locked

    def test_too_many_wrong_pins_kill_the_session(self, user_auth: AuthService) -> None:
        user_auth.set_pin("daniel", "402719")
        token, sid = self._session(user_auth)
        user_auth.lock(sid)
        for _ in range(4):
            with pytest.raises(AuthenticationFailedError, match="Restam"):
                user_auth.unlock(sid, "999999", IP)
        with pytest.raises(AuthenticationFailedError, match="Sessão encerrada"):
            user_auth.unlock(sid, "999999", IP)
        with pytest.raises(AuthenticationFailedError):
            user_auth.authenticate_session(token)


class TestApiTokens:
    def test_create_use_revoke(self, user_auth: AuthService) -> None:
        token, record = user_auth.create_token("mcp", ["status:read", "tasks:write"], None)
        assert token.startswith("chk_") and record.scopes == {Scope.STATUS_READ, Scope.TASKS_WRITE}
        principal = user_auth.authenticate_token(token, IP)
        assert principal.has(Scope.TASKS_WRITE) and not principal.has(Scope.TERMINAL)
        user_auth.revoke_token("mcp")
        with pytest.raises(AuthenticationFailedError):
            user_auth.authenticate_token(token, IP)
        user_auth.create_token("mcp", ["status:read"], None)  # nome liberado após revogar

    def test_login_attack_does_not_block_mcp_token(self, user_auth: AuthService) -> None:
        token, _ = user_auth.create_token("mcp", ["status:read"], None)
        for i in range(30):  # muitos IPs errando a senha → trava global do login
            with pytest.raises((AuthenticationFailedError, RateLimitedError)):
                user_auth.login("daniel", "errada", f"10.0.0.{i}", "", kiosk=False)
        with pytest.raises(RateLimitedError):
            user_auth.login("daniel", PASSWORD, "10.0.1.1", "", kiosk=False)
        assert user_auth.authenticate_token(token, "127.0.0.1").has(Scope.STATUS_READ)

    def test_bad_tokens_do_not_lock_out_login(self, user_auth: AuthService) -> None:
        for i in range(40):
            with pytest.raises((AuthenticationFailedError, RateLimitedError)):
                user_auth.authenticate_token("chk_falso", f"10.0.2.{i}")
        assert user_auth.login("daniel", PASSWORD, "10.0.3.1", "", kiosk=False).session

    def test_expiring_token(self, user_auth: AuthService, clock: FakeClock) -> None:
        token, _ = user_auth.create_token("temp", ["status:read"], 1)
        clock.advance(days=2)
        with pytest.raises(AuthenticationFailedError):
            user_auth.authenticate_token(token, IP)

    def test_duplicate_and_unknown(self, user_auth: AuthService) -> None:
        user_auth.create_token("a", ["status:read"], None)
        with pytest.raises(ValidationFailedError):
            user_auth.create_token("a", ["status:read"], None)
        with pytest.raises(NotFoundError):
            user_auth.revoke_token("nao-existe")

    def test_password_change_revokes_sessions(self, user_auth: AuthService) -> None:
        issued = user_auth.login("daniel", PASSWORD, IP, "", kiosk=False).session
        assert issued is not None
        assert user_auth.set_password("daniel", "outra-senha-bem-longa") == 1
        with pytest.raises(AuthenticationFailedError):
            user_auth.authenticate_session(issued.token)
        with pytest.raises(ValidationFailedError):
            user_auth.set_password("daniel", "curta")
