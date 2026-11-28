"""Identidade e autorização: quem pode fazer o quê."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from .errors import ValidationFailedError

USERNAME_RE = re.compile(r"^[a-z][a-z0-9_.-]{2,31}$")
PIN_RE = re.compile(r"^[0-9]{6,10}$")
PASSWORD_MIN = 12
PASSWORD_MAX = 256


class Scope(StrEnum):
    STATUS_READ = "status:read"
    NETWORK_READ = "network:read"
    TASKS_READ = "tasks:read"
    TASKS_WRITE = "tasks:write"
    SERVICES_RESTART = "services:restart"
    PROJECTS_READ = "projects:read"
    PROJECTS_WRITE = "projects:write"
    TERMINAL = "terminal"
    AGENTES_READ = "agentes:read"  # ver agentes (IAs), plano, atividade e a fila de decisões
    AGENTES_REPORT = "agentes:report"  # só para o hook dos agentes relatar o que fazem
    AGENTES_DECIDE = "agentes:decide"  # aprovar/negar, responder, trocar o modo, falar com os agentes
    AGENTES_CONTROLE = "agentes:controle"  # PARAR, retomar, encerrar, pânico (V3)
    MISSOES_READ = "missoes:read"  # ver missões, plano e relatório (o MCP somente leitura pode ter)
    MISSOES_WRITE = "missoes:write"  # criar, planejar, aprovar, aceitar, reverter (V3, só painel)


ALL_SCOPES = frozenset(Scope)
# Escopos só do painel (pessoa logada e desbloqueada): nenhum token, nem o do MCP, recebe.
# Decidir e controlar os agentes é do Daniel: um agente nunca aprova nem retoma a si mesmo.
PAINEL_SCOPES = frozenset({Scope.TERMINAL, Scope.AGENTES_DECIDE, Scope.AGENTES_CONTROLE, Scope.MISSOES_WRITE})
TOKEN_GRANTABLE_SCOPES = ALL_SCOPES - PAINEL_SCOPES
# Sessões do painel nunca relatam eventos de agente: isso é só do token do hook.
SESSION_SCOPES = ALL_SCOPES - {Scope.AGENTES_REPORT}
# Com a tela bloqueada, só o status geral continua visível.
LOCKED_SCOPES = frozenset({Scope.STATUS_READ})


class SessionKind(StrEnum):
    BROWSER = "browser"
    KIOSK = "kiosk"


@dataclass(frozen=True, slots=True)
class User:
    id: int
    username: str
    password_hash: str
    totp_secret: str | None
    totp_last_counter: int | None
    pin_hash: str | None


@dataclass(frozen=True, slots=True)
class Session:
    id: str
    user_id: int
    kind: SessionKind
    created_at: datetime
    expires_at: datetime
    last_seen_at: datetime
    last_activity_at: datetime
    locked: bool
    pin_failures: int
    ip: str
    user_agent: str

    def is_expired(self, now: datetime) -> bool:
        return now >= self.expires_at

    def is_idle(self, now: datetime, idle: timedelta | None) -> bool:
        return idle is not None and now - self.last_activity_at >= idle


@dataclass(frozen=True, slots=True)
class ApiToken:
    id: int
    name: str
    scopes: frozenset[Scope]
    created_at: datetime
    expires_at: datetime | None
    last_used_at: datetime | None
    revoked_at: datetime | None

    def is_active(self, now: datetime) -> bool:
        if self.revoked_at is not None:
            return False
        return self.expires_at is None or now < self.expires_at


@dataclass(frozen=True, slots=True)
class Principal:
    """Quem está fazendo a requisição, já autenticado."""

    kind: str  # "session" | "token"
    subject: str
    scopes: frozenset[Scope]
    session_id: str | None = None
    locked: bool = False

    def has(self, scope: Scope) -> bool:
        return scope in self.scopes


def validate_username(username: str) -> str:
    name = username.strip().lower()
    if not USERNAME_RE.fullmatch(name):
        raise ValidationFailedError(
            "Usuário inválido: use 3-32 caracteres minúsculos (letras, números, _ . -), começando por letra."
        )
    return name


def validate_password(password: str) -> None:
    if len(password) < PASSWORD_MIN:
        raise ValidationFailedError(f"A senha precisa ter pelo menos {PASSWORD_MIN} caracteres.")
    if len(password) > PASSWORD_MAX:
        raise ValidationFailedError("Senha longa demais.")


def validate_pin(pin: str) -> None:
    if not PIN_RE.fullmatch(pin):
        raise ValidationFailedError("O PIN precisa ter de 6 a 10 dígitos.")
    if len(set(pin)) == 1 or pin in "01234567890" or pin in "09876543210":
        raise ValidationFailedError("PIN óbvio demais (repetido ou sequencial).")


def parse_scopes(raw: Iterable[str]) -> frozenset[Scope]:
    scopes: set[Scope] = set()
    for entry in raw:
        item = entry.strip()
        if not item:
            continue
        try:
            scope = Scope(item)
        except ValueError as exc:
            raise ValidationFailedError(f"Escopo desconhecido: {item}") from exc
        if scope not in TOKEN_GRANTABLE_SCOPES:
            raise ValidationFailedError(f"O escopo '{item}' não pode ser concedido a tokens.")
        scopes.add(scope)
    if not scopes:
        raise ValidationFailedError("Informe pelo menos um escopo.")
    return frozenset(scopes)
