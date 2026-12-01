from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable
from threading import Lock

from ..domain.errors import RateLimitedError


class FailureLimiter:
    """Conta falhas (de login/TOTP) numa janela deslizante, por IP e no total.

    - Por IP: trava um atacante insistente.
    - Global: protege contra tentativas espalhadas por vários IPs da rede.
    """

    def __init__(
        self,
        per_key_max: int,
        global_max: int,
        window_seconds: float,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._per_key_max = per_key_max
        self._global_max = global_max
        self._window = window_seconds
        self._now = monotonic
        self._per_key: dict[str, deque[float]] = {}
        self._global: deque[float] = deque()
        self._lock = Lock()

    def _prune(self, q: deque[float], now: float) -> None:
        while q and q[0] <= now - self._window:
            q.popleft()

    def check(self, key: str, include_global: bool = True) -> None:
        with self._lock:
            now = self._now()
            self._prune(self._global, now)
            if include_global and len(self._global) >= self._global_max:
                retry = int(self._global[0] + self._window - now) + 1
                raise RateLimitedError("Muitas tentativas na rede. Aguarde e tente de novo.", retry)
            q = self._per_key.get(key)
            if q is not None:
                self._prune(q, now)
                if len(q) >= self._per_key_max:
                    retry = int(q[0] + self._window - now) + 1
                    raise RateLimitedError("Muitas tentativas. Aguarde e tente de novo.", retry)

    def failure(self, key: str, include_global: bool = True) -> None:
        with self._lock:
            now = self._now()
            self._per_key.setdefault(key, deque()).append(now)
            if include_global:
                self._global.append(now)
            if len(self._per_key) > 10_000:  # limite de memória contra abuso
                self._per_key.clear()

    def reset(self, key: str) -> None:
        with self._lock:
            self._per_key.pop(key, None)
