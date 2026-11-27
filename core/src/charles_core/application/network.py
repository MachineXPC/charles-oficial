from __future__ import annotations

from ..domain.network import (
    Ban,
    Connection,
    HomeLocation,
    NetworkPicture,
    SondaSnapshot,
    aggregate_destinations,
    build_threats,
)
from .cache import AsyncTTLCache
from .monitoring import SondaSnapshots
from .ports import Clock, GeoLocator


class NetworkService:
    """Monta a 'foto' da rede para o globo: para onde os nós falam e quem foi bloqueado."""

    def __init__(
        self,
        snapshots: SondaSnapshots,
        geo: GeoLocator,
        home: HomeLocation,
        clock: Clock,
        cache: AsyncTTLCache,
        ttl: float = 10.0,
    ) -> None:
        self._snapshots = snapshots
        self._geo = geo
        self._home = home
        self._clock = clock
        self._cache = cache
        self._ttl = ttl

    async def picture(self) -> NetworkPicture:
        return await self._cache.get_or_load("network", self._load, self._ttl)

    async def _load(self) -> NetworkPicture:
        snaps = await self._snapshots.all()
        connections: list[Connection] = []
        bans: list[Ban] = []
        failed: list[str] = []
        for node, snap in snaps.items():
            if isinstance(snap, SondaSnapshot):
                connections.extend(snap.connections)
                bans.extend(snap.bans)
            else:
                failed.append(node)
        return NetworkPicture(
            generated_at=self._clock.now(),
            home=self._home,
            destinations=tuple(aggregate_destinations(connections, self._geo.locate)),
            threats=tuple(build_threats(bans, self._geo.locate)),
            failed_nodes=tuple(sorted(failed)),
        )
