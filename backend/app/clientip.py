"""Which address in a request is the caller's.

Every reverse proxy appends the address it saw to X-Forwarded-For, so only the entries at the RIGHT-hand end were written
by our own infrastructure; everything left of them is whatever the caller sent. The caller's address is therefore the
first entry, counted from the right, that is not infrastructure. Infrastructure is:

  * private, loopback, link-local and other non-public addresses (Render's internal load balancer shows up as 10.x), and
  * Cloudflare's published edge ranges (Render's public traffic arrives through Cloudflare).

Entries like these are skipped, not counted; TRUSTED_PROXY_HOPS counts only the remaining (public) proxies, so
1 = "the entry the nearest public proxy wrote". Nothing here ever reads a header the caller can set to choose the
answer: forged entries sit to the left of the real one. If no usable entry is found the socket peer is used.

Cloudflare's ranges come from https://www.cloudflare.com/ips-v4 and /ips-v6 (copied 2026-12-29). If Cloudflare adds a
range that is missing here, those requests are counted by that edge address (a shared bucket, never a forged one).
"""
from __future__ import annotations

import ipaddress

CLOUDFLARE = tuple(ipaddress.ip_network(n) for n in (
    "173.245.48.0/20", "103.21.244.0/22", "103.22.200.0/22", "103.31.4.0/22", "141.101.64.0/18", "108.162.192.0/18",
    "190.93.240.0/20", "188.114.96.0/20", "197.234.240.0/22", "198.41.128.0/17", "162.158.0.0/15", "104.16.0.0/13",
    "104.24.0.0/14", "172.64.0.0/13", "131.0.72.0/22",
    "2400:cb00::/32", "2606:4700::/32", "2803:f800::/32", "2405:b500::/32", "2405:8100::/32", "2a06:98c0::/29",
    "2c0f:f248::/32"))
MAX_ENTRIES = 20            # only the right-hand end of the header is ever read


def parse(text: str):
    """An address from one header entry (an optional port or brackets are tolerated), or None."""
    value = (text or "").strip()
    if not value or len(value) > 64:
        return None
    if value.startswith("[") and "]" in value:                       # [2001:db8::1]:443
        value = value[1:value.index("]")]
    elif value.count(":") == 1 and "." in value:                      # 203.0.113.9:443
        value = value.split(":", 1)[0]
    try:
        addr = ipaddress.ip_address(value)
    except ValueError:
        return None
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        return addr.ipv4_mapped
    return addr


def kind(text: str) -> str:
    """'public' (a real, routable address), 'proxy' (a Cloudflare edge), 'private' (internal, loopback, link-local,
    shared or reserved space) or 'invalid'."""
    addr = parse(text)
    if addr is None:
        return "invalid"
    if any(addr in net for net in CLOUDFLARE if net.version == addr.version):
        return "proxy"
    return "public" if addr.is_global else "private"


def pick(chain: list[str], hops: int, peer: str) -> str:
    """The caller's address from X-Forwarded-For entries (left to right) and the socket peer."""
    if hops <= 0:
        return peer
    seen = 0
    for entry in reversed(chain[-MAX_ENTRIES:]):
        k = kind(entry)
        if k in ("private", "proxy"):
            continue                       # our own infrastructure: skipped, not counted
        if k == "invalid":
            return peer                    # something we can't read in the trusted part: don't guess
        seen += 1
        if seen == hops:
            return str(parse(entry))
    return peer


def hint(raw: str) -> str:
    """A shortened public address (a /24, or a /48 for IPv6) for the sessions list, or '' when there's nothing worth
    showing: an internal, proxy or unreadable address is no location."""
    if kind(raw) != "public":
        return ""
    addr = parse(raw)
    if isinstance(addr, ipaddress.IPv4Address):
        return ".".join(str(addr).split(".")[:3]) + ".x"
    return f"{ipaddress.ip_network(f'{addr}/48', strict=False).network_address}/48"


def display_hint(stored: str) -> str:
    """A hint saved earlier, made safe to show: hints saved before internal addresses were filtered out ('10.1.2.x',
    'fd00::/48') are dropped."""
    value = (stored or "").strip()
    if value.endswith(".x"):
        return hint(value[:-2] + ".0")
    if value.endswith("/48"):
        return hint(value[:-3])
    return ""
