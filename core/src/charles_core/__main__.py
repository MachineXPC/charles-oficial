"""Ponto de entrada do serviço: `charles-core --config /etc/charles/core.toml`."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

import uvicorn

from .api.app import create_app
from .bootstrap import build_container
from .config import ConfigError, load_settings
from .infrastructure.logging import configure_logging

DEFAULT_CONFIG = Path(os.environ.get("CHARLES_CONFIG", "/etc/charles/core.toml"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="charles-core", description="Charles V2 — API e painel")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--log-level", default=os.environ.get("CHARLES_LOG_LEVEL", "INFO"))
    args = parser.parse_args(argv)

    os.umask(0o077)
    configure_logging(args.log_level.upper())
    log = logging.getLogger("charles")
    try:
        settings = load_settings(args.config)
        container = build_container(settings)
    except ConfigError as exc:
        log.error("configuração inválida", extra={"error": str(exc)})
        print(f"ERRO: {exc}", file=sys.stderr)
        return 2

    server = settings.server
    if not server.secure_cookies and server.host not in ("127.0.0.1", "::1", "localhost"):
        log.warning("cookies sem 'Secure' fora do localhost: use só em testes")

    uvicorn.run(
        create_app(container),
        host=server.host,
        port=server.port,
        proxy_headers=True,
        forwarded_allow_ips=",".join(server.trusted_proxies),
        server_header=False,
        date_header=False,
        access_log=False,
        log_config=None,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
