"""Leitura (somente) da atividade recente do Gitea, com token de escopo read:repository."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

import httpx

from ..domain.errors import UpstreamUnavailableError
from ..domain.storage import RepoActivity


def _time(raw: Any) -> datetime | None:
    if not isinstance(raw, str):
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(UTC)
    except ValueError:
        return None


class GiteaClient:
    def __init__(self, client: httpx.AsyncClient, base_url: str) -> None:
        self._client = client
        self._base = base_url.rstrip("/") + "/api/v1"

    async def _get(self, path: str, params: dict[str, str] | None = None) -> Any:
        try:
            resp = await self._client.get(self._base + path, params=params)
        except httpx.HTTPError as exc:
            raise UpstreamUnavailableError("gitea", f"sem conexão ({type(exc).__name__})") from exc
        if resp.status_code != 200:
            raise UpstreamUnavailableError("gitea", f"HTTP {resp.status_code}")
        try:
            return resp.json()
        except ValueError as exc:
            raise UpstreamUnavailableError("gitea", "resposta inválida") from exc

    async def _last_commit(self, full_name: str) -> tuple[str, datetime | None]:
        owner, _, repo = full_name.partition("/")
        path = f"/repos/{quote(owner, safe='')}/{quote(repo, safe='')}/commits"
        try:
            data = await self._get(path, {"limit": "1", "stat": "false", "verification": "false", "files": "false"})
        except UpstreamUnavailableError:
            return "", None
        if not isinstance(data, list) or not data or not isinstance(data[0], dict):
            return "", None
        commit = data[0].get("commit") or {}
        message = str(commit.get("message") or "").strip().splitlines()
        author = commit.get("author") or {}
        return (message[0][:120] if message else ""), _time(author.get("date") if isinstance(author, dict) else None)

    async def recent_activity(self, limit: int) -> list[RepoActivity]:
        data = await self._get("/repos/search", {"sort": "updated", "order": "desc", "limit": str(limit)})
        repos = data.get("data") if isinstance(data, dict) else None
        if not isinstance(repos, list):
            raise UpstreamUnavailableError("gitea", "formato inesperado")
        valid = [r for r in repos if isinstance(r, dict) and isinstance(r.get("full_name"), str)][:limit]
        commits = await asyncio.gather(*(self._last_commit(r["full_name"]) for r in valid))
        return [
            RepoActivity(
                full_name=r["full_name"][:100],
                private=bool(r.get("private")),
                updated_at=_time(r.get("updated_at")),
                last_commit_message=msg,
                last_commit_at=when,
            )
            for r, (msg, when) in zip(valid, commits, strict=True)
        ]
