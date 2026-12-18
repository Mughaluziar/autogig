"""Verify a marketplace account with an email the platform sent: the user downloads the original message (Gmail:
Show original, then Download original; Outlook: Save as) and uploads the .eml file.

What makes the email count
  * exactly one From address, on one of the platform's email domains
  * a DKIM signature that verifies against the signing domain's key in DNS, whose d= domain is aligned with the
    From address (same platform domain), that signs the From header, and that covers the whole body (no l= tag)
  * sent in the last MAX_AGE_DAYS days: the signed Date header, or else the signature's t= time

A forwarded copy doesn't work: forwarding rewrites the message, so the platform's signature no longer matches.

What it proves: the person receives that platform's email. It doesn't by itself prove which profile; the result
records whether the handle appears in the signed message, and the address the platform wrote to (masked).

The message is checked in memory and never stored. DNS lookups go through `dns_txt`, which tests replace.
"""
import email
import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email import policy
from email.utils import getaddresses, parseaddr, parsedate_to_datetime

import dkim
from dkim import dnsplug

from .platforms import Platform, root_of

MAX_EML_BYTES = 1_000_000
MAX_AGE_DAYS = 30
MAX_SIGNATURES = 5


class ProofError(Exception):
    """The email doesn't verify the account. The message is shown to the user as it is."""


def dns_txt(name: bytes, timeout: int = 5) -> bytes | None:
    return dnsplug.get_txt(name, timeout=timeout)


@dataclass
class EmailProof:
    signing_domain: str
    sent_at: datetime
    recipient: str | None          # the address the platform wrote to, when the To header is signed
    signature_key: str             # sha256 of the signature value: one email verifies one account
    handle_seen: bool


def _crlf(raw: bytes) -> bytes:
    return re.sub(rb"(?<!\r)\n", b"\r\n", raw)


def _text(msg) -> str:
    try:
        part = msg.get_body(preferencelist=("plain", "html"))
        return part.get_content() if part is not None else ""
    except Exception:          # an odd charset or structure: the handle check is only a signal
        return ""


def _verify_signature(raw: bytes, platform: Platform, from_root: str) -> tuple[dict, tuple[bytes, ...]]:
    checker = dkim.DKIM(raw, minkey=1024, timeout=5)
    count = sum(1 for name, _ in checker.headers if name.lower() == b"dkim-signature")
    if count == 0:
        raise ProofError("This email has no DKIM signature. Upload the original message you downloaded, "
                         "not a forwarded copy.")
    for idx in range(min(count, MAX_SIGNATURES)):
        try:
            if not checker.verify(idx=idx, dnsfunc=dns_txt):
                continue
        except dkim.DKIMException:
            continue
        sig = dict(checker.signature_fields)
        signed = tuple(h.lower() for h in checker.include_headers)
        domain = sig[b"d"].decode("ascii", "replace")
        if b"l" in sig or b"from" not in signed:   # part of the body, or the sender, isn't covered
            continue
        if root_of(domain, platform.email_domains) != from_root:
            continue
        return sig, signed
    raise ProofError(f"{platform.name}'s signature on this email doesn't check out. The message may have been "
                     "changed or forwarded. Download the original message from your mailbox and upload that file.")


def check(raw: bytes, platform: Platform, handle: str, now: datetime | None = None) -> EmailProof:
    """Check `raw` (an RFC 5322 message) proves the user receives `platform`'s email. Raises ProofError."""
    now = now or datetime.now(timezone.utc)
    if len(raw) > MAX_EML_BYTES:
        raise ProofError("This file is too large. Upload a single email under 1 MB.")
    raw = _crlf(raw)
    try:
        msg = email.message_from_bytes(raw, policy=policy.default)
        froms = msg.get_all("From") or []
    except Exception:
        raise ProofError("This file isn't an email message. Upload the .eml file you downloaded.") from None
    if not froms or not msg.keys():
        raise ProofError("This file isn't an email message. Upload the .eml file you downloaded.")
    if len(froms) != 1:
        raise ProofError("This email has more than one sender, so it can't be checked.")
    sender = parseaddr(str(froms[0]))[1].lower()
    from_domain = sender.rpartition("@")[2]
    from_root = root_of(from_domain, platform.email_domains)
    if not from_root:
        raise ProofError(f"This email isn't from {platform.name}. It was sent from "
                         f"{from_domain or 'an unknown address'}; {platform.name} sends from "
                         f"{' or '.join(platform.email_domains)}.")
    try:
        sig, signed = _verify_signature(raw, platform, from_root)
    except ProofError:
        raise
    except Exception:
        raise ProofError("This email couldn't be read. Upload the .eml file you downloaded.") from None

    sent = None
    dates = msg.get_all("Date") or []
    if b"date" in signed and len(dates) == 1:
        try:
            sent = parsedate_to_datetime(str(dates[0]))
        except (TypeError, ValueError):
            sent = None
    if sent is None and b"t" in sig:
        try:
            sent = datetime.fromtimestamp(int(sig[b"t"]), timezone.utc)
        except (ValueError, OverflowError):
            sent = None
    if sent is None:
        raise ProofError("This email has no signed date, so its age can't be checked. Use a more recent email.")
    sent = sent if sent.tzinfo else sent.replace(tzinfo=timezone.utc)
    if sent > now + timedelta(days=1) or now - sent > timedelta(days=MAX_AGE_DAYS):
        raise ProofError(f"Use an email {platform.name} sent in the last {MAX_AGE_DAYS} days. "
                         f"This one is dated {sent.date().isoformat()}.")

    recipient = None
    tos = msg.get_all("To") or []
    if b"to" in signed and len(tos) == 1:
        addresses = [a for _, a in getaddresses([str(tos[0])]) if a]
        recipient = addresses[0].lower() if len(addresses) == 1 else None
    body = _text(msg)
    # The body is always covered by DKIM. Subject may be changed after signing, so it
    # only identifies a handle when this signature explicitly covers Subject.
    identity_text = body + (f"\n{msg.get('Subject', '')}" if b"subject" in signed else "")
    handle_seen = bool(handle) and re.search(rf"(?<![A-Za-z0-9_.-]){re.escape(handle)}(?![A-Za-z0-9_-])",
                                             identity_text, re.I) is not None
    return EmailProof(
        signing_domain=sig[b"d"].decode("ascii", "replace").lower(), sent_at=sent.astimezone(timezone.utc),
        recipient=recipient, handle_seen=handle_seen,
        signature_key=hashlib.sha256(re.sub(rb"\s+", b"", sig[b"b"])).hexdigest(),
    )
