from __future__ import annotations

import asyncio
import contextlib
import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .. import __version__
from ..bootstrap import Container
from ..domain.errors import (
    AuthenticationFailedError,
    ConflictError,
    DomainError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitedError,
    ServiceUnavailableError,
    SessionLockedError,
    ValidationFailedError,
    WipLimitExceededError,
)
from .agentes import agentes_router
from .auditoria import auditoria_router
from .busca import busca_router
from .caixa_preta import caixa_preta_router
from .controle import controle_router
from .git import git_router
from .middleware import AccessLogMiddleware, BodyLimitMiddleware, SecurityHeadersMiddleware
from .notas import notas_router
from .oficina import oficina_router
from .plano import plano_router
from .preferencias import preferencias_router
from .regras import regras_router
from .relatorios import relatorios_router
from .revisao import revisao_router
from .routes import auth_router, internal_router, status_router, tasks_router
from .uso import uso_router
from .workspace_routes import router as workspace_router

log = logging.getLogger(__name__)

_STATUS: dict[type[DomainError], int] = {
    AuthenticationFailedError: 401,
    PermissionDeniedError: 403,
    NotFoundError: 404,
    WipLimitExceededError: 409,
    ConflictError: 409,
    SessionLockedError: 423,
    ValidationFailedError: 422,
    RateLimitedError: 429,
    ServiceUnavailableError: 503,
}


def _error(status: int, code: str, message: str, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse({"error": code, "message": message}, status_code=status, headers=headers)


def create_app(container: Container) -> FastAPI:
    server = container.settings.server

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # Avisos no Telegram: tarefa de fundo no mesmo processo (o Core roda com 1 worker só,
        # então não há avisos duplicados).
        tasks: list[asyncio.Task[None]] = []
        if container.notifications is not None:
            tasks.append(asyncio.create_task(container.notifications.run_forever(), name="charles-avisos"))
        for name, job in container.background_jobs:
            tasks.append(asyncio.create_task(job(), name=name))
        yield
        for task in tasks:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        await container.aclose()

    app = FastAPI(
        title="Charles 3.0",
        version=__version__,
        docs_url="/api/docs" if server.enable_docs else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if server.enable_docs else None,
        lifespan=lifespan,
    )
    app.state.container = container

    @app.exception_handler(DomainError)
    async def domain_error(_: Request, exc: DomainError) -> JSONResponse:
        status = next((code for kind, code in _STATUS.items() if isinstance(exc, kind)), 400)
        headers = {"Retry-After": str(exc.retry_after_seconds)} if isinstance(exc, RateLimitedError) else None
        return _error(status, exc.code, str(exc), headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Nunca devolvemos o valor recebido (o padrão do FastAPI ecoa a entrada — inclusive senhas).
        fields = sorted({".".join(str(p) for p in err.get("loc", ()) if p != "body") for err in exc.errors()})
        return _error(422, "invalid_request", "Dados inválidos: " + ", ".join(f for f in fields if f))

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        return _error(exc.status_code, "http_error", str(exc.detail))

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        log.exception("erro inesperado", extra={"path": request.url.path})
        return _error(500, "internal_error", "Erro interno. Veja os logs do serviço.")

    app.include_router(auth_router)
    app.include_router(status_router)
    app.include_router(tasks_router)
    app.include_router(agentes_router)
    app.include_router(controle_router)
    app.include_router(preferencias_router)
    app.include_router(plano_router)
    app.include_router(caixa_preta_router)
    app.include_router(busca_router)
    app.include_router(notas_router)
    app.include_router(regras_router)
    app.include_router(uso_router)
    app.include_router(relatorios_router)
    app.include_router(auditoria_router)
    app.include_router(revisao_router)
    app.include_router(oficina_router)
    app.include_router(git_router)
    app.include_router(workspace_router)
    app.include_router(internal_router)

    @app.get("/bancada/{resto:path}", include_in_schema=False)
    async def bancada_antiga(resto: str, p: str | None = None) -> RedirectResponse:
        """Na V2 a bancada virou a página principal: endereços antigos (/bancada/...) continuam
        funcionando. Só caminhos fixos e um nome de painel validado: nada de redirecionamento aberto."""
        if resto.startswith("painel") and p and re.fullmatch(r"[a-z]{1,20}", p):
            return RedirectResponse(f"/painel.html?p={p}", status_code=301)
        return RedirectResponse("/", status_code=301)

    if server.web_dir.is_dir():
        app.mount("/", StaticFiles(directory=server.web_dir, html=True), name="painel")
    else:
        log.warning("pasta do painel (web/) não encontrada", extra={"web_dir": str(server.web_dir)})

    # A ordem importa: o último adicionado é o mais externo (cabeçalhos valem até para erros).
    app.add_middleware(AccessLogMiddleware)
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    return app
