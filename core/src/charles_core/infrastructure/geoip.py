"""Geolocalização offline de IPs (bases .mmdb gratuitas do DB-IP Lite, licença CC BY 4.0).
Nada é enviado para serviços externos: a consulta acontece no próprio Pi."""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path
from typing import Any

import maxminddb

from ..domain.network import GeoLocation

log = logging.getLogger(__name__)


class NullGeoLocator:
    def locate(self, ip: str) -> GeoLocation | None:
        return None


def _name(node: Any) -> str:
    if isinstance(node, dict):
        names = node.get("names")
        if isinstance(names, dict):
            value = names.get("pt-BR") or names.get("en") or ""
            return str(value)
    return ""


class MaxMindGeoLocator:
    def __init__(self, city_db: Path, asn_db: Path | None = None) -> None:
        self._city = maxminddb.open_database(str(city_db))
        self._asn = maxminddb.open_database(str(asn_db)) if asn_db and asn_db.exists() else None
        self._cached = lru_cache(maxsize=4096)(self._lookup)

    def locate(self, ip: str) -> GeoLocation | None:
        return self._cached(ip)

    def _lookup(self, ip: str) -> GeoLocation | None:
        try:
            record = self._city.get(ip)
        except ValueError:
            return None
        if not isinstance(record, dict):
            return None
        location = record.get("location")
        if not isinstance(location, dict):
            return None
        lat, lon = location.get("latitude"), location.get("longitude")
        if not isinstance(lat, int | float) or not isinstance(lon, int | float):
            return None
        country = record.get("country") if isinstance(record.get("country"), dict) else {}
        org = ""
        if self._asn is not None:
            try:
                asn = self._asn.get(ip)
            except ValueError:
                asn = None
            if isinstance(asn, dict):
                org = str(asn.get("autonomous_system_organization") or "")
        return GeoLocation(
            latitude=float(lat),
            longitude=float(lon),
            country_code=str(country.get("iso_code") or "") if isinstance(country, dict) else "",
            country=_name(country),
            city=_name(record.get("city")),
            organization=org[:80],
        )


def build_geolocator(city_db: Path | None, asn_db: Path | None) -> MaxMindGeoLocator | NullGeoLocator:
    if city_db is None or not city_db.exists():
        if city_db is not None:
            log.warning("base GeoIP não encontrada; globo mostrará só a lista", extra={"path": str(city_db)})
        return NullGeoLocator()
    return MaxMindGeoLocator(city_db, asn_db)
