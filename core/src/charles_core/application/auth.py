from __future__ import annotations

import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import NoReturn

from ..domain.auth import (
    ALL_SCOPES,
    LOCKED_SCOPES,
    ApiToken,
    Principal,
    Scope,
    Session,
    SessionKind,
    User,
    parse_scopes,
    validate_password,
    validate_pin,
    validate_username,
)
from ..domain.errors import AuthenticationFailedError, NotFoundError, ValidationFailedError
from .ports import (
    AuditLog,
    Clock,
    OneTimePassword,
    PasswordHasher,
    SessionRepository,
    TokenRepository,
    UserRepository,
)
from .ratelimit import FailureLimiter
from .tokens import API_TOKEN_PREFIX, CHALLENGE_PREFIX, SESSION_PREFIX, hash_token, new_token

GENERIC_LOGIN_ERROR = "Usuário ou senha incorretos."
TOTP_ISSUER = "Charles V1"
TOTP_MAX_ATTEMPTS = 3


@dataclass(frozen=True, slots=True)
class AuthSettings:
    session_ttl: timedelta = timedelta(hours=12)
    kiosk_session_ttl: timedelta = timedelta(days=30)
    idle_lock: timedelta | None = timedelta(minutes=10)
    touch_interval: timedelta = timedelta(seconds=60)
    pin_max_failures: int = 5
    totp_challenge_ttl: timedelta = timedelta(minutes=5)


@dataclass(frozen=True, slots=True)
class IssuedSession:
    token: str
    session: Session


@dataclass(frozen=True, slots=True)
class LoginOutcome:
    session: IssuedSession | None = None
    totp_challenge: str | None = None


@dataclass(slots=True)
class _Challenge:
    user_id: int
    kiosk: bool
    ip: str
    expires_at: datetime
    attempts: int = 0


@dataclass(frozen=True, slots=True)
class TotpEnrollment:
    secret: str
    uri: str


class AuthService:
    def __init__(
        self,
        users: UserRepository,
        sessions: SessionRepository,
        tokens: TokenRepository,
        hasher: PasswordHasher,
        otp: OneTimePassword,
        audit: AuditLog,
        clock: Clock,
        limiter: FailureLimiter,
        settings: AuthSettings | None = None,
        token_factory: Callable[[str], str] = new_token,
    ) -> None:
        self._users = users
        self._sessions = sessions
        self._tokens = tokens
        self._hasher = hasher
        self._otp = otp
        self._audit = audit
        self._clock = clock
        self._limiter = limiter
        self.settings = settings or AuthSettings()
        self._new_token = token_factory
        self._challenges: dict[str, _Challenge] = {}
        self._challenges_lock = threading.Lock()
        # Hash "isca": usado quando o usuário não existe, para que a resposta leve o mesmo
        # tempo de quando existe — impede descobrir nomes de usuário medindo o tempo.
        self._dummy_hash = hasher.hash(secrets.token_urlsafe(24))

    # ------------------------------------------------------------------ login
    def login(self, username: str, password: str, ip: str, user_agent: str, kiosk: bool) -> LoginOutcome:
        self._limiter.check(ip)
        user: User | None = None
        try:
            user = self._users.get_by_username(validate_username(username))
        except ValidationFailedError:
            user = None

        if user is None:
            self._hasher.verify(self._dummy_hash, password)
            self._fail(ip, "login_failed", "usuário inexistente")
        if not self._hasher.verify(user.password_hash, password):
            self._fail(ip, "login_failed", f"senha incorreta para {user.username}")

        if self._hasher.needs_rehash(user.password_hash):
            self._users.set_password(user.id, self._hasher.hash(password))

        if user.totp_secret:
            challenge = self._new_token(CHALLENGE_PREFIX)
            with self._challenges_lock:
                self._purge_challenges()
                self._challenges[hash_token(challenge)] = _Challenge(
                    user_id=user.id,
                    kiosk=kiosk,
                    ip=ip,
                    expires_at=self._clock.now() + self.settings.totp_challenge_ttl,
                )
            return LoginOutcome(totp_challenge=challenge)

        self._limiter.reset(ip)
        return LoginOutcome(session=self._open_session(user, ip, user_agent, kiosk))

    def complete_totp(self, challenge: str, code: str, ip: str, user_agent: str) -> IssuedSession:
        self._limiter.check(ip)
        key = hash_token(challenge)
        now = self._clock.now()
        with self._challenges_lock:
            entry = self._challenges.get(key)
            if entry is None or entry.expires_at <= now or entry.ip != ip:
                self._challenges.pop(key, None)
                entry = None
        if entry is None:
            self._fail(ip, "totp_failed", "desafio inválido ou expirado", "Login expirado. Comece de novo.")

        user = self._users.get(entry.user_id)
        if user is None or not user.totp_secret:
            self._fail(ip, "totp_failed", "usuário sem TOTP")

        counter = self._otp.verify(user.totp_secret, code.strip(), now, user.totp_last_counter)
        if counter is None:
            with self._challenges_lock:
                entry.attempts += 1
                if entry.attempts >= TOTP_MAX_ATTEMPTS:
                    self._challenges.pop(key, None)
            self._fail(ip, "totp_failed", f"código incorreto para {user.username}", "Código inválido.")

        with self._challenges_lock:
            self._challenges.pop(key, None)
        self._users.set_totp_counter(user.id, counter)
        self._limiter.reset(ip)
        return self._open_session(user, ip, user_agent, entry.kiosk)

    def _purge_challenges(self) -> None:
        now = self._clock.now()
        for k in [k for k, c in self._challenges.items() if c.expires_at <= now]:
            del self._challenges[k]

    def _fail(
        self, ip: str, event: str, detail: str, message: str = GENERIC_LOGIN_ERROR, *, login: bool = True
    ) -> NoReturn:
        # O limite global protege só o login: falhas de token não podem travar o login de todos,
        # e um ataque ao login não pode derrubar o MCP do Claude.
        self._limiter.failure(ip, include_global=login)
        self._audit.record(event, self._clock.now(), ip, detail)
        raise AuthenticationFailedError(message)

    def _open_session(self, user: User, ip: str, user_agent: str, kiosk: bool) -> IssuedSession:
        now = self._clock.now()
        kind = SessionKind.KIOSK if kiosk else SessionKind.BROWSER
        ttl = self.settings.kiosk_session_ttl if kiosk else self.settings.session_ttl
        token = self._new_token(SESSION_PREFIX)
        session = Session(
            id=secrets.token_hex(16),
            user_id=user.id,
            kind=kind,
            created_at=now,
            expires_at=now + ttl,
            last_seen_at=now,
            last_activity_at=now,
            locked=False,
            pin_failures=0,
            ip=ip,
            user_agent=user_agent[:200],
        )
        self._sessions.delete_expired(now)
        self._sessions.create(session, hash_token(token))
        self._audit.record("login_ok", now, ip, f"{user.username} ({kind.value})")
        return IssuedSession(token=token, session=session)

    # -------------------------------------------------------- autenticação
    def authenticate_session(self, token: str) -> Principal:
        if not token.startswith(SESSION_PREFIX):
            raise AuthenticationFailedError("Sessão inválida.")
        session = self._sessions.get_by_token_hash(hash_token(token))
        now = self._clock.now()
        if session is None:
            raise AuthenticationFailedError("Sessão inválida.")
        if session.is_expired(now):
            self._sessions.delete(session.id)
            raise AuthenticationFailedError("Sessão expirada. Entre novamente.")

        locked = session.locked
        if not locked and session.is_idle(now, self.settings.idle_lock):
            locked = True
            self._sessions.set_lock(session.id, True, session.pin_failures)
            self._audit.record("session_auto_locked", now, session.ip, session.kind.value)
        # Atualiza 'visto por último' no máximo 1x por minuto: poupa o cartão SD do Pi.
        if now - session.last_seen_at >= self.settings.touch_interval:
            self._sessions.touch(session.id, last_seen_at=now)

        return Principal(
            kind="session",
            subject=f"user:{session.user_id}",
            scopes=LOCKED_SCOPES if locked else ALL_SCOPES,
            session_id=session.id,
            locked=locked,
        )

    def authenticate_token(self, token: str, ip: str) -> Principal:
        self._limiter.check(ip, include_global=False)
        api_token = None
        if token.startswith(API_TOKEN_PREFIX):
            api_token = self._tokens.get_by_hash(hash_token(token))
        now = self._clock.now()
        if api_token is None or not api_token.is_active(now):
            self._fail(ip, "token_rejected", "token inválido, expirado ou revogado", "Token inválido.", login=False)
        if api_token.last_used_at is None or now - api_token.last_used_at >= self.settings.touch_interval:
            self._tokens.touch(api_token.id, now)
        return Principal(kind="token", subject=f"token:{api_token.name}", scopes=api_token.scopes)

    # ------------------------------------------------------ sessão do usuário
    def register_activity(self, session_id: str) -> None:
        session = self._require_session(session_id)
        if session.locked:
            return
        now = self._clock.now()
        if now - session.last_activity_at >= timedelta(seconds=15):
            self._sessions.touch(session_id, last_seen_at=now, last_activity_at=now)

    def lock(self, session_id: str) -> None:
        session = self._require_session(session_id)
        self._sessions.set_lock(session_id, True, session.pin_failures)
        self._audit.record("session_locked", self._clock.now(), session.ip, session.kind.value)

    def unlock(self, session_id: str, secret: str, ip: str) -> None:
        session = self._require_session(session_id)
        user = self._users.get(session.user_id)
        if user is None:
            raise AuthenticationFailedError("Sessão inválida.")
        expected = user.pin_hash or user.password_hash  # sem PIN cadastrado, a senha desbloqueia
        now = self._clock.now()
        if self._hasher.verify(expected, secret):
            self._sessions.set_lock(session_id, False, 0)
            self._sessions.touch(session_id, last_seen_at=now, last_activity_at=now)
            self._audit.record("session_unlocked", now, ip, session.kind.value)
            return
        failures = session.pin_failures + 1
        if failures >= self.settings.pin_max_failures:
            self._sessions.delete(session_id)
            self._audit.record("session_revoked", now, ip, "excesso de PIN incorreto")
            raise AuthenticationFailedError("Muitas tentativas. Sessão encerrada: entre novamente com sua senha.")
        self._sessions.set_lock(session_id, True, failures)
        self._audit.record("unlock_failed", now, ip, f"tentativa {failures}")
        restantes = self.settings.pin_max_failures - failures
        what = "PIN incorreto" if user.pin_hash else "Senha incorreta"
        raise AuthenticationFailedError(f"{what}. Restam {restantes} tentativa(s).")

    def logout(self, session_id: str) -> None:
        session = self._sessions.get(session_id)
        if session is not None:
            self._sessions.delete(session_id)
            self._audit.record("logout", self._clock.now(), session.ip, session.kind.value)

    def describe(self, principal: Principal) -> tuple[str, Session | None]:
        if principal.session_id is None:
            return principal.subject, None
        session = self._require_session(principal.session_id)
        user = self._users.get(session.user_id)
        return (user.username if user else "?"), session

    def has_pin(self, principal: Principal) -> bool:
        if principal.session_id is None:
            return False
        session = self._require_session(principal.session_id)
        user = self._users.get(session.user_id)
        return bool(user and user.pin_hash)

    def _require_session(self, session_id: str) -> Session:
        session = self._sessions.get(session_id)
        if session is None:
            raise AuthenticationFailedError("Sessão inválida.")
        return session

    # ------------------------------------------- administração (só via CLI)
    def _require_user(self, username: str) -> User:
        user = self._users.get_by_username(validate_username(username))
        if user is None:
            raise NotFoundError(f"Usuário '{username}' não existe.")
        return user

    def create_user(self, username: str, password: str) -> User:
        name = validate_username(username)
        validate_password(password)
        if self._users.get_by_username(name) is not None:
            raise ValidationFailedError(f"Usuário '{name}' já existe.")
        user = self._users.create(name, self._hasher.hash(password), self._clock.now())
        self._audit.record("user_created", self._clock.now(), None, name)
        return user

    def set_password(self, username: str, password: str) -> int:
        user = self._require_user(username)
        validate_password(password)
        self._users.set_password(user.id, self._hasher.hash(password))
        revoked = self._sessions.delete_for_user(user.id)
        self._audit.record("password_changed", self._clock.now(), None, f"{user.username}; {revoked} sessões")
        return revoked

    def begin_totp(self, username: str) -> TotpEnrollment:
        user = self._require_user(username)
        secret = self._otp.new_secret()
        return TotpEnrollment(secret=secret, uri=self._otp.provisioning_uri(secret, user.username, TOTP_ISSUER))

    def confirm_totp(self, username: str, secret: str, code: str) -> None:
        user = self._require_user(username)
        counter = self._otp.verify(secret, code.strip(), self._clock.now(), None)
        if counter is None:
            raise ValidationFailedError("Código não confere. Verifique o relógio do celular e tente de novo.")
        self._users.set_totp(user.id, secret)
        self._users.set_totp_counter(user.id, counter)
        self._sessions.delete_for_user(user.id)
        self._audit.record("totp_enabled", self._clock.now(), None, user.username)

    def disable_totp(self, username: str) -> None:
        user = self._require_user(username)
        self._users.set_totp(user.id, None)
        self._audit.record("totp_disabled", self._clock.now(), None, user.username)

    def set_pin(self, username: str, pin: str) -> None:
        user = self._require_user(username)
        validate_pin(pin)
        self._users.set_pin(user.id, self._hasher.hash(pin))
        self._audit.record("pin_changed", self._clock.now(), None, user.username)

    def create_token(self, name: str, scopes: list[str], ttl_days: int | None) -> tuple[str, ApiToken]:
        clean = name.strip()
        if not clean or len(clean) > 64 or not clean.replace("-", "").replace("_", "").isalnum():
            raise ValidationFailedError("Nome de token inválido (use letras, números, - e _).")
        if self._tokens.get_by_name(clean) is not None:
            raise ValidationFailedError(f"Já existe um token chamado '{clean}'. Revogue-o antes.")
        granted: frozenset[Scope] = parse_scopes(scopes)
        now = self._clock.now()
        expires = now + timedelta(days=ttl_days) if ttl_days else None
        token = self._new_token(API_TOKEN_PREFIX)
        record = self._tokens.create(clean, granted, hash_token(token), now, expires)
        self._audit.record("token_created", now, None, f"{clean}: {','.join(sorted(granted))}")
        return token, record

    def list_tokens(self) -> list[ApiToken]:
        return self._tokens.list()

    def revoke_token(self, name: str) -> None:
        if not self._tokens.revoke(name.strip(), self._clock.now()):
            raise NotFoundError(f"Token '{name}' não encontrado ou já revogado.")
        self._audit.record("token_revoked", self._clock.now(), None, name)

    def revoke_sessions(self, username: str) -> int:
        user = self._require_user(username)
        count = self._sessions.delete_for_user(user.id)
        self._audit.record("sessions_revoked", self._clock.now(), None, f"{user.username}: {count}")
        return count

    def active_sessions(self) -> list[Session]:
        return self._sessions.list_active(self._clock.now())

    @staticmethod
    def all_scopes() -> frozenset[Scope]:
        return ALL_SCOPES
