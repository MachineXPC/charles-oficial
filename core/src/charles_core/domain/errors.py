from __future__ import annotations


class DomainError(Exception):
    """Erro de regra de negócio. A mensagem é segura para mostrar ao usuário."""

    code = "domain_error"


class NotFoundError(DomainError):
    code = "not_found"


class ValidationFailedError(DomainError):
    code = "validation_failed"


class WipLimitExceededError(DomainError):
    code = "wip_limit_exceeded"


class ConflictError(DomainError):
    """A ação chegou tarde: outra pessoa (ou o terminal) já resolveu. O primeiro vence."""

    code = "conflict"


class AuthenticationFailedError(DomainError):
    code = "authentication_failed"


class PermissionDeniedError(DomainError):
    code = "permission_denied"


class SessionLockedError(DomainError):
    code = "session_locked"


class ServiceUnavailableError(DomainError):
    """Uma dependência do sistema (ex.: systemd) não respondeu: tente de novo em instantes."""

    code = "service_unavailable"


class RateLimitedError(DomainError):
    code = "rate_limited"

    def __init__(self, message: str, retry_after_seconds: int) -> None:
        super().__init__(message)
        self.retry_after_seconds = max(1, retry_after_seconds)


class UpstreamUnavailableError(Exception):
    """Uma fonte externa (Prometheus, sonda, Telegram) falhou. Não é erro de domínio:
    o Core continua respondendo com dados parciais e marca a fonte como degradada."""

    def __init__(self, source: str, detail: str) -> None:
        super().__init__(f"{source}: {detail}")
        self.source = source
        self.detail = detail
