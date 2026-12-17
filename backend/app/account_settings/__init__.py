"""Account settings that go beyond the profile: where you are signed in, two-step sign-in, and display preferences.

  devices.py      the signed-in sessions list ("Where you're signed in"), recorded as sessions are used
  two_step.py     authenticator-app codes (TOTP, RFC 6238), recovery codes, and the sign-in challenge
  preferences.py  time zone and display currency

The routes are in routers/account_settings.py (under /me/, which API keys can't call) and, for the second sign-in
step, routers/auth.py.
"""
