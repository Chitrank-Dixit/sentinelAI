"""SSRF, DNS-rebinding, and URL validation helpers for provider endpoints (SPEC-010, SPEC-011)."""

import ipaddress
import socket
from urllib.parse import urlparse

_BLOCKED_HOSTNAMES = {
    "metadata.google.internal",
    "metadata.goog",
    "169.254.169.254",
}

_METADATA_NET_V4 = ipaddress.ip_network("169.254.0.0/16")
_METADATA_NET_V6 = ipaddress.ip_network("fe80::/10")
_AWS_METADATA_V6 = ipaddress.ip_network("fd00:ec2::/32")


def validate_ip_address(ip: ipaddress.IPv4Address | ipaddress.IPv6Address, host: str) -> None:
    """Reject link-local and cloud metadata IPv4/IPv6 addresses."""
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped

    if isinstance(ip, ipaddress.IPv4Address):
        if ip in _METADATA_NET_V4:
            raise ValueError(f"Blocked link-local metadata IPv4 address: {host}")
    elif ip in _METADATA_NET_V6 or ip in _AWS_METADATA_V6:
        raise ValueError(f"Blocked link-local/metadata IPv6 address: {host}")


def validate_provider_url(url: str) -> str:
    """Validate an observability provider URL against scheme and SSRF metadata rules."""
    cleaned = url.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("Provider base_url must start with http:// or https://")
    if parsed.username or parsed.password:
        raise ValueError("Provider base_url must not contain embedded credentials")
    host = parsed.hostname
    if not host:
        raise ValueError("Provider base_url must include a valid hostname")

    normalized_host = host.lower().rstrip(".")
    if normalized_host in _BLOCKED_HOSTNAMES:
        raise ValueError(f"Blocked metadata hostname in provider URL: {host}")

    try:
        ip = ipaddress.ip_address(normalized_host)
    except ValueError:
        return cleaned

    validate_ip_address(ip, host)
    return cleaned


def resolve_and_validate_provider_url(url: str) -> str:
    """Validate URL syntax and verify DNS-resolved IPs against metadata ranges (SEC-TH-024)."""
    cleaned = validate_provider_url(url)
    parsed = urlparse(cleaned)
    host = parsed.hostname
    if not host:
        return cleaned

    try:
        ipaddress.ip_address(host.lower().rstrip("."))
        return cleaned
    except ValueError:
        pass

    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        return cleaned

    for info in infos:
        sockaddr = info[4]
        if not sockaddr:
            continue
        raw_ip = str(sockaddr[0]).split("%", 1)[0]
        try:
            resolved_ip = ipaddress.ip_address(raw_ip)
        except ValueError:
            continue
        validate_ip_address(resolved_ip, host)

    return cleaned
