"""Primitivas criptográficas: Argon2id para senhas/PIN e TOTP (RFC 6238) para 2FA."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
from datetime import UTC, datetime
from urllib.parse import quote, urlencode

from argon2 import PasswordHasher as _Argon2
from argon2 import Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class Argon2Hasher:
    """Argon2id com o perfil mínimo recomendado pela OWASP (m=46 MiB, t=1, p=1).
    Escolhido para caber com folga na RAM do Raspberry Pi 3B sem enfraquecer o hash."""

    def __init__(self, memory_kib: int = 47_104, time_cost: int = 1, parallelism: int = 1) -> None:
        self._ph = _Argon2(
            time_cost=time_cost,
            memory_cost=memory_kib,
            parallelism=parallelism,
            hash_len=32,
            salt_len=16,
            type=Type.ID,
        )

    def hash(self, secret: str) -> str:
        return self._ph.hash(secret)

    def verify(self, hashed: str, secret: str) -> bool:
        try:
            return self._ph.verify(hashed, secret)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    def needs_rehash(self, hashed: str) -> bool:
        try:
            return self._ph.check_needs_rehash(hashed)
        except InvalidHashError:
            return True


class Totp:
    """TOTP compatível com Google Authenticator, Aegis, 2FAS etc. (SHA-1, 6 dígitos, 30 s)."""

    def __init__(self, step_seconds: int = 30, digits: int = 6, window: int = 1) -> None:
        self.step = step_seconds
        self.digits = digits
        self.window = window

    def new_secret(self) -> str:
        return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")

    def provisioning_uri(self, secret: str, account: str, issuer: str) -> str:
        label = quote(f"{issuer}:{account}")
        params = urlencode({"secret": secret, "issuer": issuer, "digits": self.digits, "period": self.step})
        return f"otpauth://totp/{label}?{params}"

    def code_at(self, secret: str, counter: int) -> str:
        key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
        digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
        offset = digest[-1] & 0x0F
        value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
        return str(value % 10**self.digits).zfill(self.digits)

    def verify(self, secret: str, code: str, at: datetime, last_counter: int | None) -> int | None:
        if not code.isdigit() or len(code) != self.digits:
            return None
        current = int(at.timestamp()) // self.step
        for counter in range(current - self.window, current + self.window + 1):
            # Um código já usado não vale de novo (impede replay de quem viu você digitar).
            if last_counter is not None and counter <= last_counter:
                continue
            if hmac.compare_digest(self.code_at(secret, counter), code):
                return counter
        return None
