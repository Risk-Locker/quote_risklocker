"""Resolve client addresses without trusting arbitrary forwarding headers."""

from __future__ import annotations

from ipaddress import ip_address, ip_network
from typing import Mapping


def _is_trusted_ip(addr_str: str, trusted_networks: tuple) -> bool:
    try:
        parsed = ip_address(addr_str)
    except ValueError:
        return False
    return any(parsed in net for net in trusted_networks)


def _compiled_networks(trusted_proxy_ips: tuple[str, ...]) -> tuple:
    nets = []
    for network in trusted_proxy_ips:
        try:
            nets.append(ip_network(network, strict=False))
        except ValueError:
            continue
    return tuple(nets)


def resolve_client_ip(peer_ip: str | None, forwarded_for: str | None, trusted_proxy_ips: tuple[str, ...]) -> str:
    """Resolve client IP from peer and X-Forwarded-For by walking right-to-left past trusted proxies."""
    peer = (peer_ip or "").strip()
    try:
        parsed_peer = ip_address(peer)
    except ValueError:
        return "unknown"

    trusted_nets = _compiled_networks(trusted_proxy_ips)
    if not trusted_nets or not any(parsed_peer in net for net in trusted_nets) or not forwarded_for:
        return str(parsed_peer)

    # Walk rightmost-to-leftmost so attacker-prepended XFF hops cannot spoof client IP.
    valid_hops: list[str] = []
    for raw_hop in forwarded_for.split(","):
        hop = raw_hop.strip()
        if not hop:
            continue
        try:
            valid_hops.append(str(ip_address(hop)))
        except ValueError:
            continue

    if not valid_hops:
        return str(parsed_peer)

    for hop in reversed(valid_hops):
        if not _is_trusted_ip(hop, trusted_nets):
            return hop

    return valid_hops[0]


def resolve_client_ip_from_headers(
    peer_ip: str | None,
    headers: Mapping[str, str] | None,
    trusted_proxy_ips: tuple[str, ...],
    *,
    trust_cloudflare_headers: bool = False,
) -> str:
    """Resolve real client IP from trusted proxy headers (optional CF-Connecting-IP, X-Forwarded-For, X-Real-IP)."""
    peer = (peer_ip or "").strip()
    try:
        parsed_peer = ip_address(peer)
    except ValueError:
        return "unknown"

    trusted_nets = _compiled_networks(trusted_proxy_ips)
    if not trusted_nets or not any(parsed_peer in net for net in trusted_nets) or not headers:
        return str(parsed_peer)

    lowered = {str(k).lower(): str(v) for k, v in headers.items() if v is not None}

    if trust_cloudflare_headers:
        cf_ip = (lowered.get("cf-connecting-ip") or "").strip()
        if cf_ip:
            try:
                return str(ip_address(cf_ip))
            except ValueError:
                pass

    xff = (lowered.get("x-forwarded-for") or "").strip()
    if xff:
        return resolve_client_ip(str(parsed_peer), xff, trusted_proxy_ips)

    x_real = (lowered.get("x-real-ip") or "").strip()
    if x_real:
        try:
            return str(ip_address(x_real))
        except ValueError:
            pass

    return str(parsed_peer)


def resolve_request_client_ip(
    request,
    trusted_proxy_ips: tuple[str, ...],
    *,
    trust_cloudflare_headers: bool = False,
) -> str:
    """Resolve client IP from a FastAPI/Starlette Request."""
    peer_ip = request.client.host if getattr(request, "client", None) else None
    headers = getattr(request, "headers", None)
    return resolve_client_ip_from_headers(
        peer_ip,
        headers,
        trusted_proxy_ips,
        trust_cloudflare_headers=trust_cloudflare_headers,
    )


_LOCAL_NETWORKS = (
    ip_network("10.0.0.0/8"),
    ip_network("172.16.0.0/12"),
    ip_network("192.168.0.0/16"),
    ip_network("127.0.0.0/8"),
    ip_network("169.254.0.0/16"),
    ip_network("100.64.0.0/10"),
    ip_network("::1/128"),
    ip_network("fc00::/7"),
    ip_network("fe80::/10"),
)


def is_private_or_local_ip(ip_str: str | None) -> bool:
    if not ip_str or ip_str == "unknown":
        return True
    try:
        addr = ip_address(ip_str.strip())
    except ValueError:
        return True
    return any(addr in net for net in _LOCAL_NETWORKS) or addr.is_unspecified or addr.is_multicast


def compute_network_prefix(ip_str: str | None) -> str:
    """Return normalized /24 (IPv4) or /48 (IPv6) subnet label, or private/local."""
    if not ip_str or ip_str == "unknown":
        return "unknown"
    try:
        addr = ip_address(ip_str.strip())
    except ValueError:
        return "unknown"
    if is_private_or_local_ip(str(addr)):
        return "private/local"
    if addr.version == 4:
        return str(ip_network(f"{addr}/24", strict=False))
    return str(ip_network(f"{addr}/48", strict=False))
