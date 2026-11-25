"""Geração e hash de segredos aleatórios (sessões, tokens de API, desafios TOTP)."""

from __future__ import annotations

import hashlib
import secrets

SESSION_PREFIX = "chs_"
API_TOKEN_PREFIX = "chk_"  # noqa: S105 - prefixo público, não é segredo
CHALLENGE_PREFIX = "cht_"


def new_token(prefix: str) -> str:
    # 32 bytes = 256 bits de entropia. O prefixo ajuda scanners de segredos a reconhecer vazamentos.
    return prefix + secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """O banco guarda só o SHA-256: se o arquivo vazar, os tokens continuam inúteis."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
