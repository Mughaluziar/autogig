"""SSRF guard for user-supplied URLs that a server-side component will visit.

Two layers:
  * `url_problem(url)`      static, no network: scheme, credentials, port, hostname shape and IP literals
                            (including decimal/hex/octal forms and IPv4-mapped IPv6).
  * `resolve_problem(url)`  DNS: every address the name resolves to must be globally routable.
  * `redirect_problem(...)` follows redirects by hand, re-checking every hop (never trusts a Location header).

DNS answers can change between check and use (rebinding), so the component that actually fetches must
re-check at connect time or run in an egress-restricted network. See docs/safety-net-plan-and-automation-audit.md.
"""
import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import httpx

ALLOWED_PORTS = {None, 80, 443}
_BLOCKED_SUFFIXES = (".local", ".localhost", ".internal", ".lan", ".home", ".corp", ".intranet", ".localdomain")
MAX_REDIRECTS = 5


def _ip_literal(host: str):
    """Parse every spelling a resolver/browser would accept as an IP: dotted, decimal, hex, octal, short forms."""
    try:
        return ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        pass
    parts = host.split(".")
    if 1 <= len(parts) <= 4 and all(p and (p.isdigit() or p.lower().startswith("0x")) for p in parts):
        try:
            nums = [int(p, 0) if p.lower().startswith("0x") else int(p, 8 if len(p) > 1 and p.startswith("0") else 10)
                    for p in parts]
        except ValueError:
            return None
        value = 0
        for n in nums[:-1]:
            if n > 255:
                return None
            value = (value << 8) | n
        last_bits = 8 * (5 - len(nums))
        if nums[-1] >= 1 << last_bits:
            return None
        value = (value << last_bits) | nums[-1]
        return ipaddress.IPv4Address(value)
    return None


def _is_public(ip) -> bool:
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def url_problem(url: str) -> str | None:
    """Static check. Returns a human-readable reason, or None if the URL looks safe."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return "The URL is not valid."
    if parts.scheme not in ("http", "https"):
        return "The URL must start with http:// or https://."
    if parts.username or parts.password or "@" in parts.netloc:
        return "The URL must not contain credentials."
    host = (parts.hostname or "").rstrip(".").lower()
    if not host:
        return "The URL has no host."
    if port not in ALLOWED_PORTS:
        return "Only the standard web ports (80, 443) are allowed."
    ip = _ip_literal(host)
    if ip is not None:
        return None if _is_public(ip) else "The URL points to a private or reserved address."
    if "." not in host or host == "localhost" or host.endswith(_BLOCKED_SUFFIXES):
        return "The URL must use a public hostname."
    return None


def resolve_problem(url: str) -> str | None:
    """DNS check: all resolved addresses must be public."""
    problem = url_problem(url)
    if problem:
        return problem
    host = urlsplit(url).hostname or ""
    if _ip_literal(host) is not None:
        return None
    try:
        infos = socket.getaddrinfo(host, urlsplit(url).port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        return "The host can't be resolved."
    if not infos or any(not _is_public(ipaddress.ip_address(i[4][0])) for i in infos):
        return "The URL resolves to a private or reserved address."
    return None


async def redirect_problem(url: str, client: httpx.AsyncClient | None = None) -> str | None:
    """Follow redirects manually, validating each hop. HEAD only, no body is read."""
    own = client is None
    client = client or httpx.AsyncClient(timeout=8, follow_redirects=False)
    try:
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            problem = resolve_problem(current)
            if problem:
                return problem if current == url else f"A redirect leads somewhere unsafe: {problem}"
            try:
                r = await client.head(current)
            except httpx.HTTPError:
                return None          # unreachable is not a safety problem; the worker will report it
            if r.status_code not in (301, 302, 303, 307, 308) or "location" not in r.headers:
                return None
            current = urljoin(current, r.headers["location"])
        return "Too many redirects."
    finally:
        if own:
            await client.aclose()
