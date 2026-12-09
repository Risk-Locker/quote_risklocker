"""Reverse geocoding and place search service (Geoapify no-CC primary, Google optional, Nominatim + Photon zero-key fallbacks)."""

from __future__ import annotations

import logging
import math
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Mapping

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.tables import AuthSession, GeoAddressCache
from app.services.security_telemetry_service import format_location_label

logger = logging.getLogger(__name__)

_CACHE_TTL_DAYS = 30
_NOMINATIM_LOCK = threading.Lock()
_NOMINATIM_LAST_CALL = 0.0
_NOMINATIM_MIN_INTERVAL_SEC = 1.05

_PLUS_CODE_PREFIX_RE = re.compile(r"^[23456789CFGHJMPQRVWX]{4,8}\+[23456789CFGHJMPQRVWX]{2,4}(?:\s+|,\s*)", re.IGNORECASE)
_GOOGLE_PREFERRED_TYPES = (
    "street_address",
    "premise",
    "subpremise",
    "route",
    "point_of_interest",
    "establishment",
    "intersection",
    "neighborhood",
    "sublocality_level_1",
    "sublocality",
)


def _coord_key(lat: float, lng: float) -> str:
    return f"{round(float(lat), 4):.4f},{round(float(lng), 4):.4f}"


def _valid_coords(lat: float | None, lng: float | None) -> tuple[float, float] | None:
    if lat is None or lng is None:
        return None
    try:
        lat_f = float(lat)
        lng_f = float(lng)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(lat_f) and math.isfinite(lng_f)):
        return None
    if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lng_f <= 180.0):
        return None
    return lat_f, lng_f


def _strip_leading_plus_code(addr: str) -> str:
    cleaned = (addr or "").strip()
    if not cleaned:
        return ""
    stripped = _PLUS_CODE_PREFIX_RE.sub("", cleaned).strip(" ,")
    return stripped or cleaned


def _parse_google_geocode_payload(data: Mapping[str, Any]) -> dict[str, Any] | None:
    if data.get("status") != "OK":
        return None
    results = data.get("results")
    if not isinstance(results, list) or not results:
        return None

    def _rank(item: Mapping[str, Any]) -> tuple[int, int]:
        types = [str(t) for t in (item.get("types") or [])]
        for idx, pref in enumerate(_GOOGLE_PREFERRED_TYPES):
            if pref in types:
                return (0, idx)
        if "plus_code" in types and len(types) == 1:
            return (2, 99)
        return (1, 50)

    best = min((r for r in results if isinstance(r, Mapping)), key=_rank, default=None)
    if not best:
        return None

    raw_formatted = str(best.get("formatted_address") or "").strip()
    components = best.get("address_components") or []
    street_num = ""
    route = ""
    area = None
    city = None
    state = None
    postcode = None
    country = None

    for comp in components:
        if not isinstance(comp, Mapping):
            continue
        long_name = str(comp.get("long_name") or "").strip()
        types = set(str(t) for t in (comp.get("types") or []))
        if not long_name:
            continue
        if "street_number" in types and not street_num:
            street_num = long_name
        elif "route" in types and not route:
            route = long_name
        elif ("sublocality_level_1" in types or "sublocality" in types or "neighborhood" in types) and not area:
            area = long_name
        elif ("locality" in types or "administrative_area_level_2" in types) and not city:
            city = long_name
        elif "administrative_area_level_1" in types and not state:
            state = long_name
        elif "postal_code" in types and not postcode:
            postcode = long_name
        elif "country" in types and not country:
            country = long_name

    formatted = _strip_leading_plus_code(raw_formatted) if (street_num or route or area or city) else raw_formatted
    if not formatted:
        parts = [p for p in (" ".join(p for p in (street_num, route) if p), area, city, postcode, state, country) if p]
        formatted = ", ".join(parts)
    if not formatted:
        return None

    return {
        "formatted_address": formatted[:320],
        "area": area[:120] if area else None,
        "city": city[:120] if city else None,
        "state": state[:120] if state else None,
        "postcode": postcode[:24] if postcode else None,
        "country": country[:80] if country else None,
        "provider": "google",
    }


def _lookup_google_geocoding(lat: float, lng: float, api_key: str) -> dict[str, Any] | None:
    if not api_key:
        return None
    try:
        with httpx.Client(timeout=2.5) as client:
            resp = client.get(
                "https://maps.googleapis.com/maps/api/geocode/json",
                params={"latlng": f"{lat:.6f},{lng:.6f}", "key": api_key, "language": "en"},
            )
            if resp.status_code == 200:
                payload = resp.json()
                if isinstance(payload, Mapping):
                    return _parse_google_geocode_payload(payload)
    except Exception as exc:
        logger.debug("Google Geocoding lookup failed for %.5f,%.5f: %s", lat, lng, exc)
    return None


def _allow_nominatim_call() -> bool:
    global _NOMINATIM_LAST_CALL
    now = time.monotonic()
    with _NOMINATIM_LOCK:
        if (now - _NOMINATIM_LAST_CALL) < _NOMINATIM_MIN_INTERVAL_SEC:
            return False
        _NOMINATIM_LAST_CALL = now
        return True


def _parse_nominatim_payload(data: Mapping[str, Any]) -> dict[str, Any] | None:
    addr = data.get("address")
    if not isinstance(addr, Mapping):
        display_name = str(data.get("display_name") or "").strip()
        if not display_name:
            return None
        return {
            "formatted_address": display_name[:320],
            "area": None,
            "city": None,
            "state": None,
            "postcode": None,
            "country": None,
            "provider": "nominatim",
        }

    house = str(addr.get("house_number") or addr.get("building") or "").strip()
    road = str(addr.get("road") or addr.get("pedestrian") or addr.get("residential") or "").strip()
    area = str(
        addr.get("suburb")
        or addr.get("neighbourhood")
        or addr.get("quarter")
        or addr.get("village")
        or ""
    ).strip() or None
    city = str(addr.get("city") or addr.get("town") or addr.get("municipality") or addr.get("county") or "").strip() or None
    postcode = str(addr.get("postcode") or "").strip() or None
    state = str(addr.get("state") or addr.get("region") or "").strip() or None
    country = str(addr.get("country") or "").strip() or None

    street_line = ", ".join(p for p in (house, road) if p)
    city_line = " ".join(p for p in (postcode, city) if p)
    parts: list[str] = []
    for p in (street_line, area, city_line, state, country):
        if p and p not in parts:
            parts.append(p)

    formatted = ", ".join(parts) if parts else str(data.get("display_name") or "").strip()
    if not formatted:
        return None
    return {
        "formatted_address": formatted[:320],
        "area": area[:120] if area else None,
        "city": city[:120] if city else None,
        "state": state[:120] if state else None,
        "postcode": postcode[:24] if postcode else None,
        "country": country[:80] if country else None,
        "provider": "nominatim",
    }


def _parse_geoapify_reverse_payload(data: Mapping[str, Any]) -> dict[str, Any] | None:
    results = data.get("results")
    if not isinstance(results, list) or not results:
        return None
    item = results[0] if isinstance(results[0], Mapping) else None
    if not item:
        return None

    house = str(item.get("housenumber") or "").strip()
    street = str(item.get("street") or "").strip()
    area = str(item.get("suburb") or item.get("district") or item.get("quarter") or "").strip() or None
    city = str(item.get("city") or item.get("town") or item.get("county") or "").strip() or None
    postcode = str(item.get("postcode") or "").strip() or None
    state = str(item.get("state") or "").strip() or None
    country = str(item.get("country") or "").strip() or None

    street_line = ", ".join(p for p in (house, street) if p)
    city_line = " ".join(p for p in (postcode, city) if p)
    parts: list[str] = []
    for p in (street_line, area, city_line, state, country):
        if p and p not in parts:
            parts.append(p)

    formatted = ", ".join(parts) if parts else str(item.get("formatted") or "").strip()
    if not formatted:
        return None
    return {
        "formatted_address": formatted[:320],
        "area": area[:120] if area else None,
        "city": city[:120] if city else None,
        "state": state[:120] if state else None,
        "postcode": postcode[:24] if postcode else None,
        "country": country[:80] if country else None,
        "provider": "geoapify",
    }


def _lookup_geoapify_reverse(lat: float, lng: float, api_key: str) -> dict[str, Any] | None:
    if not api_key:
        return None
    try:
        with httpx.Client(timeout=2.5) as client:
            resp = client.get(
                "https://api.geoapify.com/v1/geocode/reverse",
                params={
                    "lat": f"{lat:.6f}",
                    "lon": f"{lng:.6f}",
                    "format": "json",
                    "lang": "en",
                    "apiKey": api_key,
                },
            )
            if resp.status_code == 200:
                payload = resp.json()
                if isinstance(payload, Mapping):
                    return _parse_geoapify_reverse_payload(payload)
    except Exception as exc:
        logger.debug("Geoapify reverse lookup failed for %.5f,%.5f: %s", lat, lng, exc)
    return None


def _lookup_nominatim_geocoding(lat: float, lng: float) -> dict[str, Any] | None:
    if not _allow_nominatim_call():
        return None
    try:
        with httpx.Client(timeout=2.5) as client:
            resp = client.get(
                "https://nominatim.openstreetmap.org/reverse",
                params={"format": "jsonv2", "lat": f"{lat:.6f}", "lon": f"{lng:.6f}", "zoom": "18", "addressdetails": "1"},
                headers={"User-Agent": "RiskLocker-Security-SOC/1.0"},
            )
            if resp.status_code == 200:
                payload = resp.json()
                if isinstance(payload, Mapping):
                    return _parse_nominatim_payload(payload)
    except Exception as exc:
        logger.debug("Nominatim reverse lookup failed for %.5f,%.5f: %s", lat, lng, exc)
    return None


def _upsert_address_cache(
    db: Session,
    key: str,
    lat: float,
    lng: float,
    resolved: Mapping[str, Any],
) -> None:
    try:
        now = datetime.now(timezone.utc)
        with db.begin_nested():
            row = db.get(GeoAddressCache, key)
            if row is None:
                row = GeoAddressCache(coord_key=key)
                db.add(row)
            row.latitude = Decimal(str(round(lat, 6)))
            row.longitude = Decimal(str(round(lng, 6)))
            row.formatted_address = str(resolved.get("formatted_address") or "")[:320]
            row.area = (str(resolved.get("area"))[:120] if resolved.get("area") else None)
            row.city = (str(resolved.get("city"))[:120] if resolved.get("city") else None)
            row.state = (str(resolved.get("state"))[:120] if resolved.get("state") else None)
            row.postcode = (str(resolved.get("postcode"))[:24] if resolved.get("postcode") else None)
            row.country = (str(resolved.get("country"))[:80] if resolved.get("country") else None)
            row.provider = str(resolved.get("provider") or "unknown")[:32]
            row.fetched_at = now
            db.flush()
    except Exception as exc:
        logger.debug("GeoAddressCache upsert skipped for %s: %s", key, exc)


def lookup_cached_gps_address(
    db: Session | Any,
    lat: float | None,
    lng: float | None,
) -> dict[str, Any] | None:
    """Strictly read-only GeoAddressCache lookup (no network, no DB flush/commit)."""
    coords = _valid_coords(lat, lng)
    if coords is None or not isinstance(db, Session):
        return None
    lat_f, lng_f = coords
    key = _coord_key(lat_f, lng_f)
    try:
        cached = db.get(GeoAddressCache, key)
        if cached is not None:
            fetched = cached.fetched_at
            if fetched.tzinfo is None:
                fetched = fetched.replace(tzinfo=timezone.utc)
            if fetched >= datetime.now(timezone.utc) - timedelta(days=_CACHE_TTL_DAYS):
                return {
                    "coord_key": cached.coord_key,
                    "formatted_address": cached.formatted_address,
                    "area": cached.area,
                    "city": cached.city,
                    "state": cached.state,
                    "postcode": cached.postcode,
                    "country": cached.country,
                    "provider": cached.provider,
                }
    except Exception as exc:
        logger.debug("GeoAddressCache read skipped for %s: %s", key, exc)
    return None


def reverse_geocode_gps(
    db: Session | Any,
    settings: Settings | None,
    lat: float | None,
    lng: float | None,
    *,
    allow_network: bool = True,
) -> dict[str, Any] | None:
    """Resolve WGS84 GPS coordinates into a full street address with DB coordinate caching."""
    coords = _valid_coords(lat, lng)
    if coords is None:
        return None
    lat_f, lng_f = coords
    key = _coord_key(lat_f, lng_f)

    cached_hit = lookup_cached_gps_address(db, lat_f, lng_f)
    if cached_hit is not None:
        return cached_hit

    app_env = os.getenv("APP_ENV", "").strip().lower()
    if not allow_network or app_env == "test":
        return None

    eff_settings = settings or get_settings()
    if settings is not None:
        geoapify_key = (getattr(eff_settings, "geoapify_api_key", "") or "").strip()
        google_key = (getattr(eff_settings, "google_maps_geocoding_api_key", "") or "").strip()
    else:
        geoapify_key = (
            getattr(eff_settings, "geoapify_api_key", "")
            or os.getenv("GEOAPIFY_API_KEY", "")
        ).strip()
        google_key = (
            getattr(eff_settings, "google_maps_geocoding_api_key", "")
            or os.getenv("GOOGLE_MAPS_GEOCODING_API_KEY", "")
            or os.getenv("GOOGLE_MAPS_API_KEY", "")
        ).strip()

    resolved = _lookup_geoapify_reverse(lat_f, lng_f, geoapify_key) if geoapify_key else None
    if resolved is None and google_key:
        resolved = _lookup_google_geocoding(lat_f, lng_f, google_key)
    if resolved is None:
        resolved = _lookup_nominatim_geocoding(lat_f, lng_f)
    if resolved is None:
        return None

    if isinstance(db, Session):
        _upsert_address_cache(db, key, lat_f, lng_f, resolved)

    return {"coord_key": key, **resolved}


def resolve_location_label(gps_address: str | None, ip_geo: Mapping[str, Any] | None) -> str:
    """Prefer exact reverse-geocoded GPS address over coarse IP city/country label."""
    clean = (gps_address or "").strip()
    if clean:
        return clean
    return format_location_label(ip_geo)


def _normalize_bbox(raw_bbox: Any) -> list[float] | None:
    if isinstance(raw_bbox, Mapping):
        try:
            vals = [float(raw_bbox["lon1"]), float(raw_bbox["lat1"]), float(raw_bbox["lon2"]), float(raw_bbox["lat2"])]
            if all(math.isfinite(v) for v in vals):
                return vals
        except (KeyError, TypeError, ValueError):
            return None
    if isinstance(raw_bbox, (list, tuple)) and len(raw_bbox) == 4:
        try:
            vals = [float(raw_bbox[0]), float(raw_bbox[1]), float(raw_bbox[2]), float(raw_bbox[3])]
            if all(math.isfinite(v) for v in vals):
                return vals
        except (TypeError, ValueError):
            return None
    return None


def _parse_geoapify_autocomplete_payload(data: Mapping[str, Any]) -> list[dict[str, Any]]:
    raw_results = data.get("results")
    if not isinstance(raw_results, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw_results:
        if not isinstance(item, Mapping):
            continue
        coords = _valid_coords(item.get("lat"), item.get("lon"))
        if coords is None:
            continue
        lat_f, lng_f = coords
        label = str(item.get("address_line1") or item.get("name") or item.get("formatted") or "").strip()
        subtitle = str(item.get("address_line2") or "").strip()
        if not label:
            continue
        if not subtitle:
            subtitle = ", ".join(
                p for p in (item.get("suburb"), item.get("city"), item.get("state"), item.get("country")) if p
            )
        out.append(
            {
                "label": label[:180],
                "subtitle": subtitle[:240],
                "lat": lat_f,
                "lng": lng_f,
                "bbox": _normalize_bbox(item.get("bbox")),
            }
        )
    return out


def _parse_photon_payload(data: Mapping[str, Any]) -> list[dict[str, Any]]:
    features = data.get("features")
    if not isinstance(features, list):
        return []
    out: list[dict[str, Any]] = []
    for feat in features:
        if not isinstance(feat, Mapping):
            continue
        geom = feat.get("geometry")
        props = feat.get("properties")
        if not isinstance(geom, Mapping) or not isinstance(props, Mapping):
            continue
        coords_raw = geom.get("coordinates")
        if not isinstance(coords_raw, (list, tuple)) or len(coords_raw) < 2:
            continue
        coords = _valid_coords(coords_raw[1], coords_raw[0])
        if coords is None:
            continue
        lat_f, lng_f = coords
        house = str(props.get("housenumber") or "").strip()
        street = str(props.get("street") or "").strip()
        name = str(props.get("name") or "").strip()
        street_line = ", ".join(p for p in (house, street) if p)
        label = name or street_line or str(props.get("city") or props.get("state") or "").strip()
        if not label:
            continue
        sub_parts: list[str] = []
        for p in (
            street_line if name and street_line and street_line != name else "",
            props.get("district") or props.get("locality"),
            props.get("postcode"),
            props.get("city") or props.get("county"),
            props.get("state"),
            props.get("country"),
        ):
            val = str(p or "").strip()
            if val and val not in sub_parts and val != label:
                sub_parts.append(val)
        # Photon extent is [minLon, maxLat, maxLon, minLat] -> normalize to [minLon, minLat, maxLon, maxLat]
        extent = props.get("extent")
        bbox = None
        if isinstance(extent, (list, tuple)) and len(extent) == 4:
            bbox = _normalize_bbox([extent[0], extent[3], extent[2], extent[1]])
        out.append(
            {
                "label": label[:180],
                "subtitle": ", ".join(sub_parts)[:240],
                "lat": lat_f,
                "lng": lng_f,
                "bbox": bbox,
            }
        )
    return out


def search_map_places(
    settings: Settings | None,
    query: str,
    *,
    bias_lat: float = 1.5469,
    bias_lng: float = 103.7128,
    limit: int = 6,
) -> dict[str, Any]:
    """Search streets, Tamans, cities, or landmarks (Geoapify primary -> Photon zero-key fallback)."""
    clean_q = (query or "").strip()
    if len(clean_q) < 2:
        return {"provider": "none", "results": []}

    app_env = os.getenv("APP_ENV", "").strip().lower()
    if app_env == "test":
        return {"provider": "test", "results": []}

    eff_limit = max(1, min(int(limit), 10))
    eff_settings = settings or get_settings()
    if settings is not None:
        geoapify_key = (getattr(eff_settings, "geoapify_api_key", "") or "").strip()
    else:
        geoapify_key = (
            getattr(eff_settings, "geoapify_api_key", "")
            or os.getenv("GEOAPIFY_API_KEY", "")
        ).strip()

    if geoapify_key:
        try:
            with httpx.Client(timeout=3.0) as client:
                resp = client.get(
                    "https://api.geoapify.com/v1/geocode/autocomplete",
                    params={
                        "text": clean_q,
                        "limit": str(eff_limit),
                        "lang": "en",
                        "format": "json",
                        "bias": f"proximity:{bias_lng:.4f},{bias_lat:.4f}",
                        "apiKey": geoapify_key,
                    },
                )
                if resp.status_code == 200:
                    payload = resp.json()
                    if isinstance(payload, Mapping):
                        return {
                            "provider": "geoapify",
                            "results": _parse_geoapify_autocomplete_payload(payload),
                        }
        except Exception as exc:
            logger.debug("Geoapify autocomplete failed for %r: %s", clean_q, exc)

    try:
        with httpx.Client(timeout=3.0) as client:
            resp = client.get(
                "https://photon.komoot.io/api/",
                params={
                    "q": clean_q,
                    "limit": str(eff_limit),
                    "lat": f"{bias_lat:.4f}",
                    "lon": f"{bias_lng:.4f}",
                },
                headers={"User-Agent": "RiskLocker-Security-SOC/1.0"},
            )
            if resp.status_code == 200:
                payload = resp.json()
                if isinstance(payload, Mapping):
                    return {
                        "provider": "photon",
                        "results": _parse_photon_payload(payload),
                    }
    except Exception as exc:
        logger.debug("Photon search failed for %r: %s", clean_q, exc)

    return {"provider": "unavailable", "results": []}


def backfill_missing_gps_addresses(db: Session, settings: Settings, limit: int = 5) -> int:
    """Background helper to populate missing gps_address on GPS-verified AuthSession rows."""
    rows = list(
        db.scalars(
            select(AuthSession)
            .where(
                AuthSession.browser_geo_lat.is_not(None),
                AuthSession.browser_geo_lng.is_not(None),
                AuthSession.gps_address.is_(None),
            )
            .order_by(AuthSession.created_at.desc())
            .limit(max(1, int(limit)))
        ).all()
    )
    if not rows:
        return 0

    updated = 0
    for s in rows:
        try:
            resolved = reverse_geocode_gps(
                db,
                settings,
                float(s.browser_geo_lat),
                float(s.browser_geo_lng),
                allow_network=True,
            )
            if resolved and resolved.get("formatted_address"):
                s.gps_address = str(resolved["formatted_address"])[:320]
                updated += 1
        except Exception as exc:
            logger.debug("GPS address backfill skipped for session %s: %s", s.id, exc)
    if updated > 0:
        db.commit()
    return updated
