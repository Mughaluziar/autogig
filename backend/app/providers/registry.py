"""Which adapter serves each capability, and whether the platform is ready to switch a real one on.

Selection is by setting (PAYMENT_RAILS_PROVIDER, CARD_ISSUING_PROVIDER, VERIFICATION_PROVIDER). Only "simulated"
exists today. Any other name fails closed: an unknown name has no adapter, and a known live adapter is refused until
FINANCE_PROVIDERS_APPROVED=true (which production config also refuses for this release).
"""
from ..config import get_settings
from .simulated import SimulatedCardIssuer, SimulatedRails

RAILS = {"simulated": SimulatedRails}
CARD_ISSUERS = {"simulated": SimulatedCardIssuer}

_overrides: dict[str, object] = {}


class ProviderUnavailable(RuntimeError):
    pass


def use(capability: str, adapter) -> None:
    """Swap an adapter (tests, staging harness). None restores the configured one."""
    if adapter is None:
        _overrides.pop(capability, None)
    else:
        _overrides[capability] = adapter


def _pick(capability: str, setting: str, table: dict):
    if capability in _overrides:
        return _overrides[capability]
    name = (getattr(get_settings(), setting) or "simulated").strip().lower()
    if name not in table:
        raise ProviderUnavailable(f"{setting.upper()}={name!r} has no adapter; available: {', '.join(table)}.")
    if name != "simulated" and not get_settings().finance_providers_approved:
        raise ProviderUnavailable(f"{name} is a live provider; it needs FINANCE_PROVIDERS_APPROVED=true.")
    return table[name]()


def rails():
    return _pick("payment_rails", "payment_rails_provider", RAILS)


def card_issuer():
    return _pick("card_issuing", "card_issuing_provider", CARD_ISSUERS)


def webhook_secret(provider: str) -> str | None:
    for pair in (get_settings().provider_webhook_secrets or "").split(","):
        name, _, secret = pair.strip().partition(":")
        if name.strip().lower() == provider.lower() and len(secret.strip()) >= 16:
            return secret.strip()
    # Sandbox protection partners outside production only (protection/events.py); production never derives a secret.
    from ..protection.events import sandbox_secret
    return sandbox_secret(provider.lower())


def readiness() -> dict:
    """Per capability: the selected provider, whether it's live, and what's still missing before a partner can be
    switched on. Reads settings only; never returns a secret."""
    from ..verification import providers as verification_providers

    s = get_settings()
    rows = []
    for capability, setting, table in (("payment_rails", "payment_rails_provider", RAILS),
                                       ("card_issuing", "card_issuing_provider", CARD_ISSUERS),
                                       ("verification", "verification_provider", verification_providers.ADAPTERS)):
        name = (getattr(s, setting) or "simulated").strip().lower()
        checks = [
            {"id": "adapter", "label": "Adapter installed", "ok": name in table,
             "detail": f"{name} adapter is installed." if name in table else f"No adapter named {name}."},
            {"id": "approved", "label": "Partner terms approved", "ok": name == "simulated" or s.finance_providers_approved,
             "detail": "Simulated provider: nothing to approve." if name == "simulated" else
             ("FINANCE_PROVIDERS_APPROVED is true." if s.finance_providers_approved else
              "Waiting for partner contracts and approved financial terms.")},
            {"id": "webhook_secret", "label": "Webhook signing secret set", "ok": bool(webhook_secret(name)),
             "detail": "Set." if webhook_secret(name) else
             f"PROVIDER_WEBHOOK_SECRETS has no secret for {name}; its webhooks are rejected."},
        ]
        mode = "simulated" if name == "simulated" else ("live" if all(c["ok"] for c in checks) else "blocked")
        rows.append({"capability": capability, "provider": name, "mode": mode, "checks": checks})
    return {"capabilities": rows, "approved": bool(s.finance_providers_approved),
            "allSimulated": all(r["provider"] == "simulated" for r in rows)}
