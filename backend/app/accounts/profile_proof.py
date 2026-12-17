"""Verify a marketplace account with a code in the user's public profile.

AutoGig gives the user a code (AG-XXXX-XXXX). They add it to their profile, AutoGig reads the public profile once
and looks for it, and they can remove it afterwards. Only the platforms in platforms.py with `profile_code` are read:
Freelancer.com through its official public users API, Contra and Dribbble through the public profile page. The
address is built from the handle on the platform's own host, never taken from the user, and a redirect may only
stay on that platform.
"""
import html
import secrets
from urllib.parse import urljoin, urlsplit

import httpx

from .platforms import Platform

CODE_DAYS = 7
MAX_PAGE_BYTES = 3_000_000
MAX_REDIRECTS = 3
USER_AGENT = "AutoGig-ProfileCheck/1.0"
_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"      # no 0/O or 1/I


class ProfileError(Exception):
    """The profile couldn't be read. `status` is the HTTP status to answer with."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def new_code() -> str:
    pick = "".join(secrets.choice(_ALPHABET) for _ in range(8))
    return f"AG-{pick[:4]}-{pick[4:]}"


def code_found(text: str, code: str) -> bool:
    return code.lower() in html.unescape(text or "").lower()


async def _freelancer_profile(client: httpx.AsyncClient, platform: Platform, handle: str) -> str:
    try:
        res = await client.get("https://www.freelancer.com/api/users/0.1/users/",
                               params={"usernames[]": handle, "profile_description": "true"})
        data = res.json() if res.status_code == 200 else {}
    except (httpx.HTTPError, ValueError):
        raise ProfileError("Freelancer.com couldn't be reached. Try again in a few minutes.") from None
    users = ((data.get("result") or {}).get("users") or {}) if data.get("status") == "success" else {}
    user = next((u for u in users.values() if str(u.get("username", "")).lower() == handle.lower()), None)
    if user is None:
        raise ProfileError(f"Freelancer.com has no public profile named {handle}.", 422)
    return f"{user.get('tagline') or ''}\n{user.get('profile_description') or ''}"


async def _profile_page(client: httpx.AsyncClient, platform: Platform, handle: str) -> str:
    url = platform.profile_url(handle)
    for _ in range(MAX_REDIRECTS + 1):
        parts = urlsplit(url)
        if parts.scheme != "https" or not platform.host_allowed(parts.hostname or ""):
            raise ProfileError(f"{platform.name} sent the profile check somewhere else. Check the handle.", 422)
        try:
            async with client.stream("GET", url) as res:
                if res.status_code in (301, 302, 303, 307, 308) and "location" in res.headers:
                    url = urljoin(url, res.headers["location"])
                    continue
                if res.status_code == 404:
                    raise ProfileError(f"{platform.name} has no public profile named {handle}.", 422)
                if res.status_code != 200:
                    raise ProfileError(f"{platform.name} didn't show the profile (status {res.status_code}). "
                                       "Try again in a few minutes.")
                body = b""
                async for chunk in res.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_PAGE_BYTES:
                        break
                return body.decode(res.encoding or "utf-8", "replace")
        except httpx.HTTPError:
            raise ProfileError(f"{platform.name} couldn't be reached. Try again in a few minutes.") from None
    raise ProfileError(f"{platform.name} redirected the profile check too many times.")


async def profile_text(platform: Platform, handle: str) -> str:
    """The public text of `handle`'s profile on `platform`. Raises ProfileError."""
    async with httpx.AsyncClient(timeout=10, follow_redirects=False, headers={"User-Agent": USER_AGENT}) as client:
        if platform.profile_code == "freelancer_api":
            return await _freelancer_profile(client, platform, handle)
        if platform.profile_code == "page":
            return await _profile_page(client, platform, handle)
    raise ProfileError(f"{platform.name} profiles can't be checked for a code. Verify with an email instead.", 422)
