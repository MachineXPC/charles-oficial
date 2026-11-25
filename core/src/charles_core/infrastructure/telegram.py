"""Envio de avisos pelo Telegram (API de bots: só HTTPS de saída, nada aberto em casa).

Cuidados:
  - O token vai na URL (é assim que a API do Telegram funciona). Por isso: o log do httpx fica em
    WARNING (configure_logging), nenhuma exceção do httpx é encadeada (o traceback poderia trazer a
    URL) e o token é validado antes (um token "estranho" não vira caminho na URL).
  - Texto puro, sem parse_mode: um resumo de alerta com "<b>" ou "*" não formata nem quebra nada.
  - Só ENVIA. O bot não lê comandos: ninguém controla o Charles pelo Telegram.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import httpx

from ..config import ConfigError
from ..domain.errors import UpstreamUnavailableError
from ..domain.notify import TELEGRAM_LIMIT

TELEGRAM_API = "https://api.telegram.org"
TOKEN_RE = re.compile(r"^\d{5,15}:[A-Za-z0-9_-]{30,64}$")


@dataclass(frozen=True, slots=True)
class ChatSeen:
    chat_id: int
    name: str
    text: str


class TelegramNotifier:
    def __init__(
        self, client: httpx.AsyncClient, token: str, chat_id: int | None, base_url: str = TELEGRAM_API
    ) -> None:
        if not TOKEN_RE.fullmatch(token):
            raise ConfigError("token do Telegram em formato inesperado (deveria ser 123456:ABC...)")
        self._client = client
        self._url = f"{base_url.rstrip('/')}/bot{token}"
        self._chat_id = chat_id

    async def _call(self, method: str, payload: dict[str, Any]) -> Any:
        try:
            resp = await self._client.post(f"{self._url}/{method}", json=payload)
        except httpx.HTTPError as exc:
            raise UpstreamUnavailableError("telegram", f"sem conexão ({type(exc).__name__})") from None
        try:
            body = resp.json()
        except ValueError:
            body = {}
        if resp.status_code != 200 or not isinstance(body, dict) or not body.get("ok"):
            description = str(body.get("description", "")) if isinstance(body, dict) else ""
            hint = {
                401: " — token errado?",
                400: " — chat_id errado? mande /start para o bot",
                403: " — bot bloqueado?",
            }
            raise UpstreamUnavailableError(
                "telegram", f"HTTP {resp.status_code} {description[:120]}{hint.get(resp.status_code, '')}".strip()
            )
        return body.get("result")

    async def send(self, text: str) -> None:
        if self._chat_id is None:
            raise ConfigError("chat_id do Telegram não configurado")
        await self._call(
            "sendMessage",
            {"chat_id": self._chat_id, "text": text[:TELEGRAM_LIMIT], "disable_web_page_preview": True},
        )

    async def recent_chats(self) -> list[ChatSeen]:
        """Quem mandou mensagem ao bot recentemente (para descobrir o chat_id na instalação)."""
        result = await self._call("getUpdates", {"limit": 50, "allowed_updates": ["message"]})
        seen: dict[int, ChatSeen] = {}
        for update in result if isinstance(result, list) else []:
            message = update.get("message") if isinstance(update, dict) else None
            chat = message.get("chat") if isinstance(message, dict) else None
            if not isinstance(chat, dict) or not isinstance(chat.get("id"), int):
                continue
            name = " ".join(str(chat.get(k, "")) for k in ("first_name", "last_name", "title")).strip()
            text = str(message.get("text", ""))[:40] if isinstance(message, dict) else ""
            seen[chat["id"]] = ChatSeen(chat["id"], name or "?", text)
        return list(seen.values())
