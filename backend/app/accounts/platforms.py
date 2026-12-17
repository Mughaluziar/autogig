"""The marketplaces a user can add, in the order the Accounts page shows them (lib/demo-engine.ts PLATFORMS_CONNECTABLE).

`domains`        hosts a profile link may use
`email_domains`  domains whose DKIM signature proves an email came from the platform. A signature counts only when
                 its d= domain and the From address belong to the same one of these (DMARC-style alignment).
`profile_code`   how a code in the user's public profile is read, or None when the platform can't be checked that
                 way: "freelancer_api" (the official public users API) or "page" (the public profile page).
                 Upwork, Fiverr, Behance, Guru and Toptal block server requests, and LinkedIn, X and Facebook forbid
                 automated access, so those verify by email only.
"""
import re
from dataclasses import dataclass
from urllib.parse import quote, urlsplit

HANDLE = re.compile(r"^[A-Za-z0-9._~-]{1,100}$")


@dataclass(frozen=True)
class Platform:
    id: str
    name: str
    domains: tuple[str, ...]
    email_domains: tuple[str, ...]
    profile_template: str | None = None
    profile_code: str | None = None
    code_where: str = ""

    def profile_url(self, handle: str) -> str | None:
        return self.profile_template.format(handle=quote(handle, safe="._~-")) if self.profile_template else None

    def host_allowed(self, host: str) -> bool:
        return root_of(host, self.domains) is not None

    def out(self) -> dict:
        return {"id": self.id, "name": self.name, "domains": list(self.domains),
                "emailDomains": list(self.email_domains), "profileUrlExample": self.profile_url("your-name"),
                "methods": {"profileCode": self.profile_code is not None, "platformEmail": True},
                "codeWhere": self.code_where or None}


PLATFORMS = (
    Platform("upwork", "Upwork", ("upwork.com",), ("upwork.com",), "https://www.upwork.com/freelancers/{handle}"),
    Platform("fiverr", "Fiverr", ("fiverr.com",), ("fiverr.com",), "https://www.fiverr.com/{handle}"),
    Platform("linkedin", "LinkedIn", ("linkedin.com",), ("linkedin.com",), "https://www.linkedin.com/in/{handle}"),
    Platform("reddit", "Reddit", ("reddit.com",), ("reddit.com", "redditmail.com"), "https://www.reddit.com/user/{handle}"),
    Platform("facebook", "Facebook Marketplace", ("facebook.com",), ("facebook.com", "facebookmail.com"),
             "https://www.facebook.com/{handle}"),
    Platform("twitter", "X / Twitter", ("x.com", "twitter.com"), ("x.com", "twitter.com"), "https://x.com/{handle}"),
    Platform("shopify", "Shopify", ("shopify.com",), ("shopify.com",)),
    Platform("freelancer", "Freelancer.com", ("freelancer.com",), ("freelancer.com",),
             "https://www.freelancer.com/u/{handle}", "freelancer_api",
             "your Freelancer.com profile summary (Edit profile, then Summary)"),
    Platform("toptal", "Toptal", ("toptal.com",), ("toptal.com",), "https://www.toptal.com/resume/{handle}"),
    Platform("contra", "Contra", ("contra.com",), ("contra.com",), "https://contra.com/{handle}", "page",
             "the start of your Contra bio"),
    Platform("peopleperhour", "PeoplePerHour", ("peopleperhour.com",), ("peopleperhour.com",)),
    Platform("guru", "Guru", ("guru.com",), ("guru.com",)),
    Platform("weworkremotely", "We Work Remotely", ("weworkremotely.com",), ("weworkremotely.com",)),
    Platform("dribbble", "Dribbble", ("dribbble.com",), ("dribbble.com",), "https://dribbble.com/{handle}", "page",
             "the start of your Dribbble bio"),
    Platform("behance", "Behance", ("behance.net",), ("behance.net",), "https://www.behance.net/{handle}"),
)
_BY_KEY = {key: p for p in PLATFORMS for key in (p.id, p.name.lower())}


def get(key: str | None) -> Platform | None:
    """A platform by id ("upwork") or by the name the browser stored ("Upwork", "Freelancer.com")."""
    return _BY_KEY.get((key or "").strip().lower())


def root_of(domain: str, roots: tuple[str, ...]) -> str | None:
    """The entry of `roots` that `domain` is, or is a subdomain of."""
    domain = (domain or "").strip().rstrip(".").lower()
    return next((r for r in roots if domain == r or domain.endswith("." + r)), None)


def clean_handle(value: str) -> str | None:
    """A handle without a leading @ or surrounding spaces, or None when it isn't one."""
    handle = (value or "").strip().lstrip("@").strip()
    return handle if HANDLE.match(handle) else None


def profile_url_problem(platform: Platform, url: str) -> str | None:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.username or parts.password or parts.port not in (None, 443):
        return "The profile link must be an https:// link."
    if not platform.host_allowed(parts.hostname or ""):
        return f"The profile link must be on {' or '.join(platform.domains)}."
    return None
