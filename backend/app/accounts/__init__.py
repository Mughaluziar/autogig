"""Marketplace accounts: the freelancing profiles a user works from (Upwork, Fiverr, Freelancer.com…) and how far
AutoGig trusts each one.

Levels
  self_declared  the user typed the handle. Nothing is proven.
  verified       the user proved they control it: a code in their public profile (profile_proof.py), or a recent
                 email the platform signed with DKIM (email_proof.py)
  connected      the platform's API is connected for this profile (an Orders account with an API connection)

AutoGig never signs in to a marketplace and never stores marketplace passwords.
"""
