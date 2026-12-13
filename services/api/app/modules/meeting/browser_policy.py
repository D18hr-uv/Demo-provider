"""P10-02 what the demo browser may reach (spec "Browser worker security", ADR-010).

A URL is allowed only if it is http(s) and either
- its origin is exactly a configured sandbox origin (the local sample product), or
- its host is on the demo's allowed domains AND every address it resolves to is public.

Everything else — other hosts, file:/data:/javascript:, loopback, private ranges, link-local and
the cloud metadata address, CGNAT, multicast — is blocked. Resolving and checking every address
also stops DNS rebinding to an internal address.
"""

import ipaddress
import socket
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

Resolver = Callable[..., list[Any]]


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    reason: str


def origin(url: str) -> str:
    p = urlparse(url)
    port = p.port or (443 if p.scheme == "https" else 80)
    return f"{p.scheme}://{(p.hostname or '').lower()}:{port}"


def is_public(ip: str) -> bool:
    addr = ipaddress.ip_address(ip.split("%", 1)[0])
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr.is_global and not addr.is_multicast


def host_allowed(host: str, domains: list[str]) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def check_url(
    url: str,
    allowed_domains: list[str],
    sandbox_origins: list[str],
    resolve: Resolver = socket.getaddrinfo,
) -> Verdict:
    try:
        p = urlparse(url)
        host = (p.hostname or "").lower()
        _ = p.port  # raises on a malformed port
    except ValueError:
        return Verdict(False, "malformed address")
    if p.scheme not in ("http", "https") or not host:
        return Verdict(False, f"scheme {p.scheme or 'none'} is not allowed")
    if origin(url) in {origin(o) for o in sandbox_origins}:
        return Verdict(True, "sandbox")
    try:
        ipaddress.ip_address(host.strip("[]"))
        return Verdict(False, "IP addresses are not allowed")
    except ValueError:
        pass
    if not host_allowed(host, allowed_domains):
        return Verdict(False, f"{host} is not on the allowed list")
    try:
        infos = resolve(host, None)
    except (OSError, UnicodeError):
        return Verdict(False, f"{host} does not resolve")
    ips = {info[4][0] for info in infos}
    if not ips:
        return Verdict(False, f"{host} does not resolve")
    if not all(is_public(ip) for ip in ips):
        return Verdict(False, f"{host} resolves to a private or internal address")
    return Verdict(True, "allowed domain")
