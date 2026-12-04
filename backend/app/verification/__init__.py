"""Verification system: identity (KYC/ID), background, credit, bank-account and income checks.

  providers.py  the VerificationProvider interface and the simulated provider (deterministic test values)
  service.py    consent, check lifecycle, outcomes and their side effects (risk flags, capital KYC, bank accounts),
                staff review, verification levels, expiry

SIMULATED. No third party is contacted until a partner adapter is registered in providers.py and selected with
VERIFICATION_PROVIDER (refused until FINANCE_PROVIDERS_APPROVED=true). Raw identifiers are never stored: identity
documents and bank accounts keep the last four characters and an HMAC fingerprint; dates of birth keep the year.
HTTP routes: app/routers/verification.py (user) and app/routers/compliance.py (staff review).
"""
