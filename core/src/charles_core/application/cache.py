from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

T = TypeVar("T")


class AsyncTTLCache:
    """Cache em memória com expiração e 'single-flight': se vários clientes pedem o
    mesmo dado ao mesmo tempo, só uma consulta vai ao Prometheus/agente."""

    def __init__(self, monotonic: Callable[[], float] = time.monotonic) -> None:
        self._now = monotonic
        self._entries: dict[str, tuple[float, Any]] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    def _fresh(self, key: str) -> tuple[bool, Any]:
        entry = self._entries.get(key)
        if entry is not None and entry[0] > self._now():
            return True, entry[1]
        return False, None

    async def get_or_load(self, key: str, loader: Callable[[], Awaitable[T]], ttl: float) -> T:
        hit, value = self._fresh(key)
        if hit:
            return value  # type: ignore[no-any-return]
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            hit, value = self._fresh(key)
            if hit:
                return value  # type: ignore[no-any-return]
            loaded = await loader()
            self._entries[key] = (self._now() + ttl, loaded)
            return loaded

    def invalidate(self, key: str | None = None) -> None:
        if key is None:
            self._entries.clear()
        else:
            self._entries.pop(key, None)
