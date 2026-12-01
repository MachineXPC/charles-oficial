"""Middlewares ASGI puros (leves para o Pi): cabeçalhos de segurança, limite de corpo e log."""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

log = logging.getLogger("charles.http")

# Política para o painel (V2): só carrega código do próprio servidor. Nada inline, nada de terceiros.
# Isso bloqueia praticamente todo XSS mesmo que algum dado malicioso chegue à tela.
PAGE_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "font-src 'self'; connect-src 'self'; frame-src 'self'; frame-ancestors 'none'; "
    "base-uri 'none'; form-action 'self'; object-src 'none'; worker-src 'none'"
)
LONG_LIVED = frozenset({"/api/v1/eventos"})
API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"

_COMMON = [
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"x-frame-options", b"DENY"),
    (b"cross-origin-opener-policy", b"same-origin"),
    (b"cross-origin-resource-policy", b"same-origin"),
    (
        b"permissions-policy",
        b"camera=(), microphone=(), geolocation=(), usb=(), payment=(), serial=()",
    ),
]


def _is_api(path: str) -> bool:
    return path.startswith(("/api/", "/internal/")) or path == "/healthz"


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        api = _is_api(scope.get("path", ""))

        async def wrapped(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = [
                    (k, v)
                    for k, v in message.get("headers", [])
                    if k.lower() not in {b"server", b"content-security-policy", b"cache-control"}
                ]
                headers.extend(_COMMON)
                headers.append((b"content-security-policy", (API_CSP if api else PAGE_CSP).encode()))
                headers.append((b"cache-control", b"no-store" if api else b"no-cache"))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, wrapped)


class BodyLimitMiddleware:
    """Recusa corpos maiores que o limite (proteção contra esgotar a RAM do Pi)."""

    def __init__(self, app: ASGIApp, max_bytes: int = 64 * 1024) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        for key, value in scope.get("headers", []):
            if key == b"content-length":
                try:
                    too_big = int(value) > self.max_bytes
                except ValueError:
                    too_big = True
                if too_big:
                    await _reject(send, 413, b'{"error":"payload_too_large","message":"Corpo grande demais."}')
                    return

        received = 0

        async def limited() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise _PayloadTooLargeError
            return message

        try:
            await self.app(scope, limited, send)
        except _PayloadTooLargeError:
            await _reject(send, 413, b'{"error":"payload_too_large","message":"Corpo grande demais."}')


class _PayloadTooLargeError(Exception):
    pass


async def _reject(send: Send, status: int, body: bytes) -> None:
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
        }
    )
    await send({"type": "http.response.body", "body": body})


class AccessLogMiddleware:
    """Registra só erros e requisições lentas: o painel consulta a API a cada poucos
    segundos e logar tudo desgastaria o cartão SD à toa."""

    def __init__(self, app: ASGIApp, slow_ms: float = 1500.0) -> None:
        self.app = app
        self.slow_ms = slow_ms

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        start = time.perf_counter()
        status = 500

        async def wrapped(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = int(message["status"])
            await send(message)

        try:
            await self.app(scope, receive, wrapped)
        finally:
            elapsed = (time.perf_counter() - start) * 1000
            # O fluxo ao vivo (SSE) fica aberto por horas de propósito: não é "lento".
            slow = elapsed >= self.slow_ms and scope.get("path") not in LONG_LIVED
            if status >= 400 or slow:
                client = scope.get("client") or ("?", 0)
                log.info(
                    "http",
                    extra={
                        "method": scope.get("method"),
                        "path": scope.get("path"),
                        "status": status,
                        "ms": round(elapsed, 1),
                        "ip": client[0],
                    },
                )
