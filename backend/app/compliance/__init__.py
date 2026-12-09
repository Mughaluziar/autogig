"""Finance compliance: the controls shared by verification, early payments, protection and provider integration.

  permissions.py     staff roles -> permissions (owners hold all); FastAPI guard
  audit.py           append-only, hash-chained audit log with chain verification and CSV export
  approvals.py       maker-checker approvals with separation of duties and idempotent execution
  risk.py            risk flags (raise, triage, gate) and the advance/protection risk scores
  finance_config.py  versioned, bounded fee and policy configuration (changes are themselves approvals)
  dashboard.py       read models for the compliance dashboard

Everything here is SIMULATED-SETTLEMENT-SAFE: it records decisions and state, and moves no money by itself.
HTTP routes: app/routers/compliance.py. Docs: docs/finance-compliance.md.
"""
