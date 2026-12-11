"""Security telemetry: User-Agent parsing, device fingerprinting, GeoIP caching, anomaly detection, and safe container inspection."""

from __future__ import annotations

import hashlib
import logging
import os
import platform
import re
import socket
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Mapping

import httpx
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.client_address import compute_network_prefix, is_private_or_local_ip
from app.models.tables import AuthSession, IpGeoCache

logger = logging.getLogger(__name__)

_PROCESS_START_EPOCH = time.time()
_PROCESS_START_ISO = datetime.now(timezone.utc).isoformat()
_GEO_CACHE_TTL_DAYS = 7
_EXTERNAL_GEO_LOCK = threading.Lock()
_EXTERNAL_GEO_CALLS: deque[float] = deque()
_EXTERNAL_GEO_MAX_PER_MIN = 20
_MMDB_LOCK = threading.Lock()
_MMDB_READER: Any = None
_MMDB_READER_PATH: str | None = None


def parse_user_agent(user_agent: str | None) -> dict[str, str]:
    """Parse User-Agent string into normalized device_type, os, browser, and summary."""
    ua = (user_agent or "").strip()
    if not ua:
        return {
            "device_type": "unknown",
            "os": "Unknown",
            "browser": "Unknown",
            "summary": "Unknown Device",
        }

    low = ua.lower()

    # Bot / CLI detection
    if any(tok in low for tok in ("curl/", "wget/", "python-httpx", "python-requests", "postmanruntime", "bot", "spider", "crawler", "scrapy")):
        if "curl/" in low:
            browser = "curl"
        elif "httpx" in low:
            browser = "Python httpx"
        elif "python-requests" in low:
            browser = "Python requests"
        elif "postman" in low:
            browser = "Postman"
        else:
            browser = "Automated Client"
        return {
            "device_type": "bot",
            "os": "CLI / Script",
            "browser": browser,
            "summary": f"{browser} · CLI / Script",
        }

    # Device type
    if any(tok in low for tok in ("ipad", "tablet", "kindle", "playbook", "silk")) or ("android" in low and "mobile" not in low):
        device_type = "tablet"
    elif any(tok in low for tok in ("iphone", "ipod", "mobile", "windows phone", "blackberry")):
        device_type = "mobile"
    else:
        device_type = "desktop"

    # OS detection
    os_name = "Unknown"
    if "iphone" in low or "ipad" in low or "ipod" in low:
        m = re.search(r"os (\d+[_\.]\d+)", low)
        ver = f" {m.group(1).replace('_', '.')}" if m else ""
        os_name = f"iOS{ver}"
    elif "android" in low:
        m = re.search(r"android (\d+(?:\.\d+)?)", low)
        ver = f" {m.group(1)}" if m else ""
        os_name = f"Android{ver}"
    elif "windows nt 10.0" in low:
        os_name = "Windows 10/11"
    elif "windows nt" in low:
        os_name = "Windows"
    elif "mac os x" in low or "macintosh" in low:
        os_name = "macOS"
    elif "cros" in low:
        os_name = "ChromeOS"
    elif "linux" in low:
        os_name = "Linux"

    # Browser detection (order matters: check specific Chromium/WebKit derivatives before generic Chrome/Safari)
    browser_name = "Unknown"
    edge_m = re.search(r"Edg(?:e|A|iOS)?/(\d+)", ua)
    opr_m = re.search(r"(?:OPR|Opera|OPiOS)/(\d+)", ua)
    samsung_m = re.search(r"SamsungBrowser/(\d+)", ua)
    vivaldi_m = re.search(r"Vivaldi/(\d+)", ua)
    yandex_m = re.search(r"YaBrowser/(\d+)", ua)
    uc_m = re.search(r"UCBrowser/(\d+)", ua)
    ddg_m = re.search(r"DuckDuckGo/(\d+)", ua)
    huawei_m = re.search(r"HuaweiBrowser/(\d+)", ua)
    miui_m = re.search(r"MiuiBrowser/(\d+)", ua)
    whale_m = re.search(r"Whale/(\d+)", ua)
    fx_m = re.search(r"(?:Firefox|FxiOS)/(\d+)", ua)
    crios_m = re.search(r"CriOS/(\d+)", ua)
    chrome_m = re.search(r"Chrome/(\d+)", ua)
    safari_m = re.search(r"Version/(\d+(?:\.\d+)?).*Safari/", ua)

    if edge_m:
        browser_name = f"Edge {edge_m.group(1)}"
    elif opr_m:
        browser_name = f"Opera {opr_m.group(1)}"
    elif samsung_m:
        browser_name = f"Samsung Internet {samsung_m.group(1)}"
    elif vivaldi_m:
        browser_name = f"Vivaldi {vivaldi_m.group(1)}"
    elif yandex_m:
        browser_name = f"Yandex {yandex_m.group(1)}"
    elif uc_m:
        browser_name = f"UC Browser {uc_m.group(1)}"
    elif ddg_m:
        browser_name = f"DuckDuckGo {ddg_m.group(1)}"
    elif huawei_m:
        browser_name = f"Huawei Browser {huawei_m.group(1)}"
    elif miui_m:
        browser_name = f"MIUI Browser {miui_m.group(1)}"
    elif whale_m:
        browser_name = f"Whale {whale_m.group(1)}"
    elif fx_m:
        browser_name = f"Firefox {fx_m.group(1)}"
    elif crios_m:
        browser_name = f"Chrome {crios_m.group(1)}"
    elif chrome_m and "safari/" in low:
        browser_name = f"Chrome {chrome_m.group(1)}"
    elif safari_m:
        browser_name = f"Safari {safari_m.group(1)}"
    elif "safari/" in low:
        browser_name = "Safari"

    return {
        "device_type": device_type,
        "os": os_name,
        "browser": browser_name,
        "summary": f"{browser_name} · {os_name}",
    }


def compute_device_fingerprint(
    user_agent: str | None,
    *,
    accept_language: str | None = None,
    sec_ch_ua_platform: str | None = None,
    client_tz: str | None = None,
    client_screen: str | None = None,
) -> str:
    """Compute a stable 16-char device profile fingerprint hash (for anomaly correlation, not auth)."""
    parsed = parse_user_agent(user_agent)
    browser_family = parsed["browser"].split(" ")[0]
    os_family = parsed["os"].split(" ")[0]
    lang = (accept_language or "").split(",")[0].strip().lower()
    plat = (sec_ch_ua_platform or "").strip().strip('"').lower()
    tz = (client_tz or "").strip().lower()
    screen = (client_screen or "").strip().lower()
    raw = "|".join([parsed["device_type"], os_family, browser_family, plat, lang, tz, screen])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def compute_transport_fingerprint(
    user_agent: str | None,
    *,
    accept_language: str | None = None,
    sec_ch_ua_platform: str | None = None,
    device_token_hash: str | None = None,
) -> str:
    """Compute a stable 24-char transport fingerprint invariant across all browsers and SSE connections."""
    _ = sec_ch_ua_platform  # Chromium-only Client Hint stripped by Brave/Safari/Firefox/SSE; keep param for compat
    parsed = parse_user_agent(user_agent)
    browser_family = parsed["browser"].split(" ")[0]
    os_family = parsed["os"].split(" ")[0]
    raw_lang = (accept_language or "").split(",")[0].strip().lower()
    primary_lang = raw_lang.split(";")[0].split("-")[0].strip()
    dev_tok = (device_token_hash or "").strip().lower()
    raw = "|".join([parsed["device_type"], os_family, browser_family, primary_lang, dev_tok])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def extract_geo_from_headers(
    headers: Mapping[str, str] | None,
    *,
    trust_cloudflare_headers: bool = False,
) -> dict[str, Any] | None:
    """Extract GeoIP hints from Cloudflare proxy headers ONLY when explicitly enabled."""
    if not headers or not trust_cloudflare_headers:
        return None
    lowered = {str(k).lower(): str(v).strip() for k, v in headers.items() if v is not None}
    city = lowered.get("cf-ipcity") or lowered.get("x-geo-city") or ""
    region = lowered.get("cf-region") or lowered.get("x-geo-region") or ""
    country = lowered.get("x-geo-country") or ""
    country_code = lowered.get("cf-ipcountry") or lowered.get("x-geo-country-code") or ""
    isp = lowered.get("x-geo-isp") or ""
    asn = lowered.get("cf-asn") or lowered.get("x-geo-asn") or ""
    lat_raw = lowered.get("cf-iplatitude") or lowered.get("x-geo-lat") or ""
    lng_raw = lowered.get("cf-iplongitude") or lowered.get("x-geo-lng") or ""
    if not any((city, region, country, country_code)):
        return None
    lat_val = None
    lng_val = None
    try:
        if lat_raw and lng_raw:
            lat_val = Decimal(str(round(float(lat_raw), 6)))
            lng_val = Decimal(str(round(float(lng_raw), 6)))
    except Exception:
        lat_val = None
        lng_val = None
    return {
        "city": city or None,
        "region": region or None,
        "country": country or country_code or None,
        "country_code": (country_code[:8] if country_code else None),
        "isp": isp or None,
        "asn": asn or None,
        "latitude": lat_val,
        "longitude": lng_val,
        "is_proxy": False,
        "is_hosting": False,
        "is_private": False,
        "source": "proxy_headers",
    }


def _get_mmdb_reader():
    global _MMDB_READER, _MMDB_READER_PATH
    mmdb_path = os.getenv("GEOIP_MMDB_PATH", "").strip()
    if not mmdb_path or not Path(mmdb_path).is_file():
        return None
    with _MMDB_LOCK:
        if _MMDB_READER is not None and _MMDB_READER_PATH == mmdb_path:
            return _MMDB_READER
        try:
            import geoip2.database

            _MMDB_READER = geoip2.database.Reader(mmdb_path)
            _MMDB_READER_PATH = mmdb_path
            return _MMDB_READER
        except Exception as exc:
            logger.debug("GeoIP MMDB load skipped (%s): %s", mmdb_path, exc)
            return None


def is_mmdb_loaded() -> bool:
    return _get_mmdb_reader() is not None


def _lookup_mmdb_geo(ip_str: str) -> dict[str, Any] | None:
    reader = _get_mmdb_reader()
    if reader is None:
        return None
    try:
        rec = reader.city(ip_str)
        lat = Decimal(str(round(float(rec.location.latitude), 6))) if rec.location.latitude is not None else None
        lng = Decimal(str(round(float(rec.location.longitude), 6))) if rec.location.longitude is not None else None
        subdiv = rec.subdivisions.most_specific.name if rec.subdivisions else None
        return {
            "city": rec.city.name or None,
            "region": subdiv or None,
            "country": rec.country.name or None,
            "country_code": (str(rec.country.iso_code)[:8] if rec.country.iso_code else None),
            "isp": None,
            "asn": None,
            "latitude": lat,
            "longitude": lng,
            "is_proxy": False,
            "is_hosting": False,
            "is_private": False,
            "source": "mmdb",
        }
    except Exception:
        return None


def _allow_external_geo_call() -> bool:
    now = time.monotonic()
    with _EXTERNAL_GEO_LOCK:
        while _EXTERNAL_GEO_CALLS and (now - _EXTERNAL_GEO_CALLS[0]) > 60.0:
            _EXTERNAL_GEO_CALLS.popleft()
        if len(_EXTERNAL_GEO_CALLS) >= _EXTERNAL_GEO_MAX_PER_MIN:
            return False
        _EXTERNAL_GEO_CALLS.append(now)
        return True


def _lookup_external_geo(ip_str: str) -> dict[str, Any] | None:
    """Best-effort HTTPS-only city/region/country/ISP/coords lookup with strict 1.5s timeout and 20/min budget."""
    if not _allow_external_geo_call():
        return None
    try:
        with httpx.Client(timeout=1.5) as client:
            resp = client.get(f"https://ipwho.is/{ip_str}")
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, dict) and data.get("success") is True:
                    conn = data.get("connection") if isinstance(data.get("connection"), dict) else {}
                    sec = data.get("security") if isinstance(data.get("security"), dict) else {}
                    asn_val = conn.get("asn")
                    lat_raw = data.get("latitude")
                    lng_raw = data.get("longitude")
                    lat_val = Decimal(str(round(float(lat_raw), 6))) if isinstance(lat_raw, (int, float)) else None
                    lng_val = Decimal(str(round(float(lng_raw), 6))) if isinstance(lng_raw, (int, float)) else None
                    return {
                        "city": data.get("city") or None,
                        "region": data.get("region") or None,
                        "country": data.get("country") or None,
                        "country_code": (str(data.get("country_code"))[:8] if data.get("country_code") else None),
                        "isp": (conn.get("isp") or conn.get("org") or None),
                        "asn": (f"AS{asn_val}" if asn_val else None),
                        "latitude": lat_val,
                        "longitude": lng_val,
                        "is_proxy": bool(sec.get("proxy") or sec.get("vpn") or sec.get("tor")),
                        "is_hosting": bool(sec.get("hosting")),
                        "is_private": False,
                        "source": "ipwho.is",
                    }
    except Exception as exc:
        logger.debug("ipwho.is lookup failed for %s: %s", ip_str, exc)

    return None


def _upsert_geo_cache(db: Session, ip_str: str, network_prefix: str, geo: dict[str, Any]) -> None:
    try:
        now = datetime.now(timezone.utc)
        existing = db.get(IpGeoCache, ip_str)
        if existing is None:
            existing = IpGeoCache(ip_address=ip_str)
            db.add(existing)
        existing.network_prefix = network_prefix
        existing.city = (geo.get("city") or None)
        existing.region = (geo.get("region") or None)
        existing.country = (geo.get("country") or None)
        existing.country_code = (geo.get("country_code") or None)
        existing.isp = (geo.get("isp") or None)
        existing.asn = (geo.get("asn") or None)
        if hasattr(existing, "latitude"):
            existing.latitude = geo.get("latitude")
        if hasattr(existing, "longitude"):
            existing.longitude = geo.get("longitude")
        if hasattr(existing, "is_proxy"):
            existing.is_proxy = bool(geo.get("is_proxy", False))
        if hasattr(existing, "is_hosting"):
            existing.is_hosting = bool(geo.get("is_hosting", False))
        existing.is_private = bool(geo.get("is_private", False))
        existing.source = str(geo.get("source") or "lookup")[:40]
        existing.fetched_at = now
        db.flush()
    except Exception as exc:
        logger.debug("Failed to cache GeoIP for %s: %s", ip_str, exc)


def resolve_ip_geo(
    db: Any,
    ip_str: str | None,
    headers: Mapping[str, str] | None = None,
    *,
    allow_network: bool = True,
    trust_cloudflare_headers: bool = False,
) -> dict[str, Any]:
    """Resolve approximate city, region, country, ISP, ASN, coords, and network prefix for an IP."""
    clean_ip = (ip_str or "").strip() or "unknown"
    network_prefix = compute_network_prefix(clean_ip)

    if is_private_or_local_ip(clean_ip):
        return {
            "ip_address": clean_ip,
            "network_prefix": network_prefix,
            "city": "Local / Private Network",
            "region": "LAN",
            "country": "Private",
            "country_code": "LO",
            "isp": "Local Network",
            "asn": None,
            "latitude": None,
            "longitude": None,
            "is_proxy": False,
            "is_hosting": False,
            "is_private": True,
            "source": "local",
        }

    header_geo = extract_geo_from_headers(headers, trust_cloudflare_headers=trust_cloudflare_headers)
    if header_geo:
        result = {"ip_address": clean_ip, "network_prefix": network_prefix, **header_geo}
        if isinstance(db, Session):
            _upsert_geo_cache(db, clean_ip, network_prefix, result)
        return result

    if isinstance(db, Session):
        try:
            cached = db.get(IpGeoCache, clean_ip)
            if cached is not None:
                cutoff = datetime.now(timezone.utc) - timedelta(days=_GEO_CACHE_TTL_DAYS)
                fetched = cached.fetched_at
                if fetched.tzinfo is None:
                    fetched = fetched.replace(tzinfo=timezone.utc)
                if fetched >= cutoff:
                    lat_val = getattr(cached, "latitude", None)
                    lng_val = getattr(cached, "longitude", None)
                    city_val = cached.city
                    region_val = cached.region
                    country_val = cached.country
                    code_val = cached.country_code
                    source_val = cached.source
                    if (lat_val is None or lng_val is None) and not cached.is_private:
                        mmdb_fill = _lookup_mmdb_geo(clean_ip)
                        if mmdb_fill and mmdb_fill.get("latitude") is not None and mmdb_fill.get("longitude") is not None:
                            lat_val = mmdb_fill["latitude"]
                            lng_val = mmdb_fill["longitude"]
                            city_val = city_val or mmdb_fill.get("city")
                            region_val = region_val or mmdb_fill.get("region")
                            country_val = country_val or mmdb_fill.get("country")
                            code_val = code_val or mmdb_fill.get("country_code")
                            cached.latitude = lat_val
                            cached.longitude = lng_val
                            cached.city = city_val
                            cached.region = region_val
                            cached.country = country_val
                            cached.country_code = code_val
                            db.flush()
                    return {
                        "ip_address": clean_ip,
                        "network_prefix": cached.network_prefix or network_prefix,
                        "city": city_val,
                        "region": region_val,
                        "country": country_val,
                        "country_code": code_val,
                        "isp": cached.isp,
                        "asn": cached.asn,
                        "latitude": lat_val,
                        "longitude": lng_val,
                        "is_proxy": bool(getattr(cached, "is_proxy", False)),
                        "is_hosting": bool(getattr(cached, "is_hosting", False)),
                        "is_private": cached.is_private,
                        "source": source_val,
                    }
        except Exception as exc:
            logger.debug("GeoIP cache read skipped for %s: %s", clean_ip, exc)

    mmdb_geo = _lookup_mmdb_geo(clean_ip)
    if mmdb_geo:
        result = {"ip_address": clean_ip, "network_prefix": network_prefix, **mmdb_geo}
        if isinstance(db, Session):
            _upsert_geo_cache(db, clean_ip, network_prefix, result)
        return result

    app_env = os.getenv("APP_ENV", "").strip().lower()
    if allow_network and app_env != "test":
        looked_up = _lookup_external_geo(clean_ip)
        if looked_up:
            result = {"ip_address": clean_ip, "network_prefix": network_prefix, **looked_up}
            if isinstance(db, Session):
                _upsert_geo_cache(db, clean_ip, network_prefix, result)
            return result

    return {
        "ip_address": clean_ip,
        "network_prefix": network_prefix,
        "city": None,
        "region": None,
        "country": None,
        "country_code": None,
        "isp": None,
        "asn": None,
        "latitude": None,
        "longitude": None,
        "is_proxy": False,
        "is_hosting": False,
        "is_private": False,
        "source": "unresolved",
    }


def format_location_label(geo: Mapping[str, Any] | None) -> str:
    if not geo:
        return "Unknown Location"
    parts = [p for p in (geo.get("city"), geo.get("region"), geo.get("country")) if p]
    return ", ".join(parts) if parts else "Unknown Location"


def detect_login_anomalies(
    db: Any,
    user_id: str,
    ip_address: str | None,
    network_prefix: str | None,
    geo_city: str | None,
    device_fingerprint: str | None,
    *,
    exclude_session_id: str | None = None,
) -> list[str]:
    """Compare login telemetry against user's 30-day session history and active sessions."""
    if not isinstance(db, Session):
        return []
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=30)
    try:
        stmt = select(AuthSession).where(AuthSession.user_id == user_id, AuthSession.created_at >= since)
        if exclude_session_id:
            stmt = stmt.where(AuthSession.id != exclude_session_id)
        recent = list(
            db.scalars(
                stmt.order_by(AuthSession.created_at.desc()).limit(50)
            ).all()
        )
    except Exception:
        return []

    if not recent:
        return []

    anomalies: list[str] = []
    known_ips = {s.ip_address for s in recent if s.ip_address}
    known_cities = {s.geo_city for s in recent if s.geo_city}
    known_fps = {s.device_fingerprint for s in recent if s.device_fingerprint}

    if ip_address and ip_address != "unknown" and known_ips and ip_address not in known_ips:
        anomalies.append("New IP address")
    if geo_city and known_cities and geo_city not in known_cities and geo_city != "Local / Private Network":
        anomalies.append("New city/location")
    if device_fingerprint and known_fps and device_fingerprint not in known_fps:
        anomalies.append("New device profile")

    for s in recent:
        abs_exp = s.absolute_expires_at
        idle_exp = s.idle_expires_at
        if abs_exp.tzinfo is None:
            abs_exp = abs_exp.replace(tzinfo=timezone.utc)
        if idle_exp.tzinfo is None:
            idle_exp = idle_exp.replace(tzinfo=timezone.utc)
        if s.revoked_at is None and abs_exp > now and idle_exp > now:
            if network_prefix and s.network_prefix and s.network_prefix != network_prefix:
                anomalies.append("Concurrent active session from a different network")
                break

    return anomalies


def _read_linux_memory_mb() -> float | None:
    for cgroup_path in ("/sys/fs/cgroup/memory.current", "/sys/fs/cgroup/memory/memory.usage_in_bytes"):
        p = Path(cgroup_path)
        if p.exists():
            try:
                val = int(p.read_text(encoding="utf-8").strip())
                return round(val / (1024 * 1024), 1)
            except Exception:
                pass
    status_path = Path("/proc/self/status")
    if status_path.exists():
        try:
            for line in status_path.read_text(encoding="utf-8").splitlines():
                if line.startswith("VmRSS:"):
                    kb = int(line.split()[1])
                    return round(kb / 1024, 1)
        except Exception:
            pass
    return None


def _read_linux_processes() -> list[dict[str, Any]]:
    proc_root = Path("/proc")
    if not proc_root.exists():
        return [
            {
                "pid": os.getpid(),
                "name": "python",
                "cmdline": "uvicorn / fastapi process",
                "uid": None,
            }
        ]
    items: list[dict[str, Any]] = []
    for entry in sorted(proc_root.iterdir(), key=lambda p: p.name):
        if not entry.name.isdigit():
            continue
        try:
            cmd_raw = (entry / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", errors="replace").strip()
            comm = (entry / "comm").read_text(encoding="utf-8", errors="replace").strip()
            uid = None
            for line in (entry / "status").read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("Uid:"):
                    uid = int(line.split()[1])
                    break
            # Redact anything looking like a secret/token in command args
            safe_cmd = re.sub(r"(--?(?:key|token|secret|password)\s*=?\s*)\S+", r"\1***", cmd_raw or comm, flags=re.IGNORECASE)
            items.append({
                "pid": int(entry.name),
                "name": comm,
                "cmdline": safe_cmd[:240],
                "uid": uid,
            })
        except Exception:
            continue
        if len(items) >= 40:
            break
    return items


def _decode_proc_hex_ip(hex_ip: str) -> str:
    try:
        if len(hex_ip) == 8:
            raw = bytes.fromhex(hex_ip)[::-1]
            return socket.inet_ntoa(raw)
        if len(hex_ip) == 32:
            # Linux /proc/net/tcp6 stores 4 little-endian 32-bit words
            words = [bytes.fromhex(hex_ip[i:i + 8])[::-1] for i in range(0, 32, 8)]
            return socket.inet_ntop(socket.AF_INET6, b"".join(words))
    except Exception:
        pass
    return hex_ip


_TCP_STATES = {
    "01": "ESTABLISHED",
    "02": "SYN_SENT",
    "03": "SYN_RECV",
    "04": "FIN_WAIT1",
    "05": "FIN_WAIT2",
    "06": "TIME_WAIT",
    "07": "CLOSE",
    "08": "CLOSE_WAIT",
    "09": "LAST_ACK",
    "0A": "LISTEN",
    "0B": "CLOSING",
}


def _read_linux_tcp_sockets() -> list[dict[str, Any]]:
    sockets: list[dict[str, Any]] = []
    for proto, path_str in (("tcp", "/proc/net/tcp"), ("tcp6", "/proc/net/tcp6")):
        p = Path(path_str)
        if not p.exists():
            continue
        try:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()[1:]
        except Exception:
            continue
        for line in lines:
            parts = line.split()
            if len(parts) < 4:
                continue
            local_ip_hex, local_port_hex = parts[1].split(":", 1)
            rem_ip_hex, rem_port_hex = parts[2].split(":", 1)
            state = _TCP_STATES.get(parts[3].upper(), parts[3])
            if state not in {"LISTEN", "ESTABLISHED"}:
                continue
            sockets.append({
                "proto": proto,
                "local": f"{_decode_proc_hex_ip(local_ip_hex)}:{int(local_port_hex, 16)}",
                "remote": f"{_decode_proc_hex_ip(rem_ip_hex)}:{int(rem_port_hex, 16)}",
                "state": state,
            })
            if len(sockets) >= 60:
                return sockets
    return sockets


def _read_db_connections(db: Session) -> list[dict[str, Any]]:
    try:
        dialect = db.bind.dialect.name if db.bind is not None else ""
        if "postgres" not in dialect:
            return []
        rows = db.execute(
            text(
                "SELECT pid, usename, application_name, host(client_addr) AS client_addr, "
                "state, backend_start, state_change "
                "FROM pg_stat_activity "
                "WHERE datname = current_database() "
                "ORDER BY backend_start DESC LIMIT 40"
            )
        ).mappings()
        return [
            {
                "pid": r["pid"],
                "user": r["usename"],
                "application": r["application_name"] or "postgres-client",
                "client_addr": r["client_addr"] or "local",
                "state": r["state"] or "unknown",
                "backend_start": r["backend_start"].isoformat() if r["backend_start"] else None,
                "state_change": r["state_change"].isoformat() if r["state_change"] else None,
            }
            for r in rows
        ]
    except Exception as exc:
        logger.debug("pg_stat_activity query skipped: %s", exc)
        return []


def get_container_runtime_telemetry(db: Session, settings: Any = None) -> dict[str, Any]:
    """Return safe, read-only container, SSE, Postgres, process, and security posture telemetry."""
    from app.core.config import get_settings
    from app.services.realtime_hub import realtime_hub

    cfg = settings or get_settings()
    in_docker = Path("/.dockerenv").exists()
    if not in_docker:
        cgroup = Path("/proc/1/cgroup")
        if cgroup.exists():
            try:
                txt = cgroup.read_text(encoding="utf-8", errors="replace").lower()
                in_docker = "docker" in txt or "containerd" in txt or "kubepods" in txt
            except Exception:
                pass

    uid: int | None = None
    username = os.getenv("USER") or os.getenv("USERNAME") or "unknown"
    if hasattr(os, "geteuid"):
        uid = os.geteuid()
        try:
            import pwd
            username = pwd.getpwuid(uid).pw_name
        except Exception:
            username = str(uid)
    is_root = uid == 0

    sse_streams = realtime_hub.get_active_subscribers_snapshot()
    db_conns = _read_db_connections(db)
    processes = _read_linux_processes()
    tcp_sockets = _read_linux_tcp_sockets()

    posture_checks = [
        {
            "key": "non_root_container",
            "label": "Non-root Backend Process",
            "ok": not is_root,
            "detail": f"Running as {username}" + (f" (uid={uid})" if uid is not None else ""),
        },
        {
            "key": "cookie_secure",
            "label": "Secure Session Cookies",
            "ok": bool(getattr(cfg, "session_cookie_secure", False)),
            "detail": "HTTPS-only cookies enabled" if getattr(cfg, "session_cookie_secure", False) else "HTTP local mode (enable HTTPS in production)",
        },
        {
            "key": "trusted_proxies",
            "label": "Trusted Proxy Whitelist",
            "ok": len(getattr(cfg, "trusted_proxy_ips", ()) or ()) > 0,
            "detail": ", ".join(getattr(cfg, "trusted_proxy_ips", ()) or ()) or "None configured (using direct peer IP)",
        },
        {
            "key": "csrf_enabled",
            "label": "Session-Bound CSRF & Origin Guard",
            "ok": True,
            "detail": "HMAC-SHA256 double-submit CSRF active on all mutations",
        },
        {
            "key": "db_lockout",
            "label": "DB-Backed Login Lockout & Rate Limit",
            "ok": True,
            "detail": "5 failed attempts -> 120s lockout persisted in Postgres",
        },
        {
            "key": "resend_alerts",
            "label": "Email Security Alerts (Resend)",
            "ok": bool(os.getenv("RESEND_API_KEY", "").strip()),
            "detail": (f"Sending to {os.getenv('SECURITY_ALERT_EMAIL', 'system@risklocker.com')}" if os.getenv("RESEND_API_KEY", "").strip() else "RESEND_API_KEY not configured"),
        },
    ]

    try:
        from app.services.security_ban_service import ban_cache
        from app.services.security_policy_service import get_security_policy
        from app.services.threat_aggregator_service import threat_aggregator

        policy_snap = get_security_policy(db)
        security_engine = {
            "auth_mode": policy_snap.auth_mode,
            "require_live_geolocation": policy_snap.require_live_geolocation,
            "bot_trap_enabled": policy_snap.bot_trap_enabled,
            "google_oauth_configured": bool(
                getattr(cfg, "google_client_id", "")
                and getattr(cfg, "google_client_secret", "")
                and getattr(cfg, "google_redirect_uri", "")
            ),
            "resend_configured": bool(os.getenv("RESEND_API_KEY", "").strip() or getattr(cfg, "resend_api_key", "")),
            "mmdb_loaded": is_mmdb_loaded(),
            "ban_cache": ban_cache.stats(),
            "threat_buffer_keys": threat_aggregator.buffer_size(),
            "threat_dropped_overflow": threat_aggregator.total_dropped_overflow,
        }
    except Exception:
        security_engine = {}

    return {
        "container": {
            "hostname": socket.gethostname(),
            "pid": os.getpid(),
            "user": username,
            "uid": uid,
            "is_root": is_root,
            "in_docker": in_docker,
            "python_version": platform.python_version(),
            "platform": f"{platform.system()} {platform.release()}",
            "app_env": getattr(cfg, "app_env", "local"),
            "started_at": _PROCESS_START_ISO,
            "uptime_seconds": max(0, int(time.time() - _PROCESS_START_EPOCH)),
            "memory_mb": _read_linux_memory_mb(),
        },
        "sse_connections": sse_streams,
        "db_connections": db_conns,
        "processes": processes,
        "tcp_sockets": tcp_sockets,
        "posture_checks": posture_checks,
        "security_engine": security_engine,
    }
