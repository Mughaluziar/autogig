"""Outbound email — free-tier friendly, zero extra dependencies.

Two providers, tried in order (first configured wins):
  1. Resend API        (resend.com — 3,000 emails/mo free; env RESEND_API_KEY)
  2. Any SMTP          (Brevo 300/day, MailerSend, Gmail app password;
                        env SMTP_HOST / SMTP_USER / SMTP_PASSWORD)

SMTP uses stdlib smtplib inside a thread so the event loop never blocks.
Everything degrades to a no-op when unconfigured — never breaks a request.
"""
import asyncio
import logging
import re
import smtplib
import ssl
from html import escape, unescape
from email.message import EmailMessage

import httpx

from .config import get_settings

log = logging.getLogger("autopilot.email")


def enabled() -> bool:
    s = get_settings()
    return bool(s.resend_api_key or s.smtp_configured)


async def _send_resend(to: str, subject: str, html: str) -> bool:
    s = get_settings()
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {s.resend_api_key}"},
                json={"from": s.resend_from, "to": [to], "subject": subject, "html": html, "text": plain_text(html)},
            )
        if response.is_success:
            return True
        log.warning("Resend rejected email (HTTP %s)", response.status_code)
    except Exception as exc:
        log.warning("Resend delivery failed (%s)", type(exc).__name__)
    return False


def _smtp_send_sync(to: str, subject: str, html_body: str) -> bool:
    s = get_settings()
    try:
        msg = EmailMessage()
        msg["From"] = s.smtp_from or s.smtp_user
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(plain_text(html_body))
        msg.add_alternative(html_body, subtype="html")
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(msg)
        return True
    except Exception as exc:
        log.warning("SMTP delivery failed (%s)", type(exc).__name__)
        return False


async def send_email(to: str, subject: str, html: str) -> bool:
    """Send a single email. Returns True on success; never raises."""
    s = get_settings()
    if s.resend_api_key:
        if await _send_resend(to, subject, html):
            return True
    if s.smtp_configured:
        return await asyncio.to_thread(_smtp_send_sync, to, subject, html)
    return False


# --------------------------------------------------------------------------- #
# Templates
# --------------------------------------------------------------------------- #
# Table layout with inline styles: mail clients ignore most CSS. Every link goes to the public website.
_FONT = "font-family:Inter,-apple-system,'Segoe UI',Arial,sans-serif"


def _layout(title: str, body_html: str, *, preheader: str = "", button: tuple[str, str] | None = None) -> str:
    """`title` and `body_html` are trusted markup: callers escape anything a person typed."""
    site = escape(get_settings().site_url)
    action = ""
    if button:
        label, url = button
        action = f"""
<p style="margin:28px 0 8px">
  <a href="{escape(url)}" style="display:inline-block;background:#5b5bf6;color:#ffffff;{_FONT};font-size:15px;font-weight:600;text-decoration:none;padding:14px 26px;border-radius:10px">{label}</a>
</p>
<p style="{_FONT};font-size:12px;line-height:1.5;color:#8b93a7;margin:0;word-break:break-all">Or open {escape(url)}</p>"""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AutoGig</title>
<style>@media (max-width:620px){{.card{{padding:28px 20px!important}}.shell{{padding:16px 8px!important}}}}</style>
</head>
<body style="margin:0;padding:0;background:#f2f3f9">
<div style="display:none;max-height:0;overflow:hidden;opacity:0">{preheader}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f2f3f9">
<tr><td class="shell" align="center" style="padding:40px 16px">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px">
    <tr><td style="background:#11132a;background-image:linear-gradient(120deg,#11132a,#2b2470 55%,#5b5bf6);border-radius:16px 16px 0 0;padding:24px 36px">
      <a href="{site}" style="{_FONT};font-size:20px;font-weight:800;letter-spacing:-.3px;color:#ffffff;text-decoration:none">AutoGig</a>
    </td></tr>
    <tr><td class="card" style="background:#ffffff;border-radius:0 0 16px 16px;padding:36px">
      <h1 style="{_FONT};font-size:23px;line-height:1.3;color:#14162b;margin:0 0 16px">{title}</h1>
      <div style="{_FONT};font-size:15px;line-height:1.65;color:#404660">{body_html}</div>{action}
    </td></tr>
    <tr><td style="{_FONT};font-size:12px;line-height:1.7;color:#8b93a7;text-align:center;padding:22px 16px">
      Sent by <a href="{site}" style="color:#5b5bf6;text-decoration:none">AutoGig</a> because of activity involving this address.<br>
      <a href="{site}/legal/privacy" style="color:#8b93a7">Privacy</a> &nbsp;·&nbsp; <a href="{site}/legal/terms" style="color:#8b93a7">Terms</a>
    </td></tr>
  </table>
</td></tr>
</table>
</body>
</html>"""


def plain_text(html: str) -> str:
    """The text alternative of a message: links are kept as addresses."""
    text = re.sub(r"(?is)<(head|style)\b.*?</\1>|<div style=\"display:none.*?</div>", " ", html)
    text = re.sub(r'(?is)<a\s[^>]*href="([^"]*)"[^>]*>(.*?)</a>', r"\2 (\1)", text)
    text = re.sub(r"(?i)</(p|h1|li|tr|div)>|<br\s*/?>", "\n", text)
    text = unescape(re.sub(r"<[^>]+>", "", text))
    return "\n".join(line for line in (" ".join(l.split()) for l in text.splitlines()) if line)


def _wrap(title: str, body_html: str) -> str:
    return _layout(title, body_html)


def _first(name: str) -> str:
    return escape((name.strip() or "there").split()[0])


def _code_block(code: str) -> str:
    return (f'<p style="font-size:34px;font-weight:800;letter-spacing:10px;color:#14162b;background:#f2f3ff;'
            f'border-radius:12px;text-align:center;padding:18px 8px;margin:22px 0">{escape(code)}</p>')


def welcome_email(name: str, role: str) -> tuple[str, str]:
    site = get_settings().site_url
    if role == "investor":
        body = """
<p>Your <b>investor</b> account is ready. To fund early payments for verified freelancers:</p>
<ol>
  <li><b>Verify your identity</b> and attest your accredited or professional investor status.</li>
  <li><b>Read the risk disclosure</b>: advances can default, and the protection fund is not insurance.</li>
  <li><b>Deposit</b> once an operator approves your verification.</li>
</ol>
<p>The program currently runs in <b>simulated settlement</b>: no real money moves.</p>"""
    elif role == "admin":
        body = """
<p>Your <b>agency</b> account is ready. Here is what to do first:</p>
<ol>
  <li><b>Freelancer pool</b>: publish a project spec and collect proposals.</li>
  <li><b>Messages</b>: talk to freelancers before you choose.</li>
  <li><b>Job Radar</b>: find openings that match your team.</li>
</ol>"""
    else:
        body = """
<p>Your <b>freelancer</b> account is ready. Here is what to do first:</p>
<ol>
  <li><b>Job Radar</b>: enter your skills and get openings ranked by match.</li>
  <li><b>Specs</b>: browse agency projects and send a proposal.</li>
  <li><b>AI proposals</b>: draft a tailored bid, then review and send it yourself.</li>
</ol>"""
    return ("Welcome to AutoGig", _layout(f"Welcome aboard, {_first(name)}!", body,
                                          preheader="Your AutoGig account is ready.",
                                          button=("Open AutoGig", f"{site}/login")))


def verification_email(name: str, code: str, minutes: int) -> tuple[str, str]:
    return (
        f"{code} is your AutoGig verification code",
        _layout(f"Confirm your email, {_first(name)}", f"""
<p>Enter this code on the verification page:</p>{_code_block(code)}
<p>The code expires in {minutes} minutes and works only for your account. Never share it: AutoGig will not ask you for it.</p>
<p>If you didn't ask for this, you can ignore this email.</p>""",
                preheader=f"Your verification code expires in {minutes} minutes.",
                button=("Enter your code", f"{get_settings().site_url}/verify-email")),
    )


def signup_proof_email(code: str, minutes: int) -> tuple[str, str]:
    return (
        "Confirm your AutoGig signup",
        _layout("Confirm your email to finish signing up", f"""
<p>Paste this code into the signup form. It expires in {minutes} minutes.</p>
<p style="word-break:break-all;color:#14162b;background:#f2f3ff;border-radius:12px;padding:16px;font-size:15px"><code>{escape(code)}</code></p>
<p>If you did not request this code, you can ignore this email: no account is created without it.</p>""",
                preheader="Your signup code.", button=("Return to signup", f"{get_settings().site_url}/signup")),
    )


def password_changed_email(name: str) -> tuple[str, str]:
    return (
        "Your AutoGig password was changed",
        _layout(f"Your password was changed, {_first(name)}", """
<p>The password of your AutoGig account has just been changed, and other sessions were signed out.</p>
<p>If this was you, there is nothing to do. If it wasn't, reset your password now.</p>""",
                preheader="If this wasn't you, reset your password now.",
                button=("Reset your password", f"{get_settings().site_url}/forgot-password")),
    )


def security_change_email(name: str, change: str) -> tuple[str, str]:
    """A notice after a sign-in setting changed. `change` is one plain sentence, for example
    "Two-step sign-in was turned off."."""
    return (
        "A sign-in setting of your AutoGig account changed",
        _layout(f"Your sign-in settings changed, {_first(name)}", f"""
<p>{escape(change)}</p>
<p>If this was you, there is nothing to do. If it wasn't, reset your password now and review your sign-in settings.</p>""",
                preheader="If this wasn't you, reset your password now.",
                button=("Review your settings", f"{get_settings().site_url}/dashboard/settings")),
    )


def email_change_code_email(name: str, code: str, minutes: int) -> tuple[str, str]:
    return (
        f"{code} confirms your new AutoGig email address",
        _layout(f"Confirm your new email, {_first(name)}", f"""
<p>Someone asked to use this address as the sign-in email of an AutoGig account. Enter this code on the settings page to confirm:</p>{_code_block(code)}
<p>The code expires in {minutes} minutes. If this wasn't you, ignore this email: nothing changes without the code.</p>""",
                preheader="Confirm your new sign-in address.", button=("Open AutoGig", f"{get_settings().site_url}/login")),
    )


def email_change_notice_email(name: str, new_email: str, changed: bool) -> tuple[str, str]:
    first = _first(name)
    if changed:
        subject, title = "Your AutoGig sign-in email was changed", f"Your email was changed, {first}"
        body = (f"<p>The sign-in email of your AutoGig account is now <strong>{escape(new_email)}</strong>. All other sessions were signed out.</p>"
                "<p>If you didn't do this, reset your password straight away and contact support: someone with your password and access to that mailbox made the change.</p>")
    else:
        subject, title = "Someone asked to change your AutoGig sign-in email", f"Email change requested, {first}"
        body = (f"<p>A request was made to change the sign-in email of your account to <strong>{escape(new_email)}</strong>. "
                "Nothing changes until a code sent to that address is entered.</p>"
                "<p>If this wasn't you, change your password now: the request needed your password.</p>")
    return subject, _layout(title, body, preheader="A security notice about your account.",
                            button=("Secure your account", f"{get_settings().site_url}/forgot-password"))


def pay_link_reminder_email(name: str, title: str, body: str) -> tuple[str, str]:
    """To the owner of a pay link. `title` and `body` are plain text (the body holds the client name they typed)."""
    return (
        f"AutoGig: {title}",
        _layout(f"{escape(title)}, {_first(name)}", f"<p>{escape(body)}</p>", preheader=escape(title),
                button=("Open your invoices", f"{get_settings().site_url}/dashboard/money/invoices")),
    )


def reset_email(name: str, link: str, minutes: int) -> tuple[str, str]:
    return (
        "Reset your AutoGig password",
        _layout(f"Reset your password, {_first(name)}", f"""
<p>We received a request to reset your password. Use the button below to choose a new one.</p>
<p>The link works once and expires in {minutes} minutes. If you didn't ask for this, ignore this email:
your password stays as it is.</p>""", preheader=f"This link expires in {minutes} minutes.",
                button=("Choose a new password", link)),
    )
