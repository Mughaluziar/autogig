# Synthetic QA accounts: delete on or after 2027-01-04

Delete only on or after 2027-01-04. Do not delete now. Do not delete any other account.

| Account | Role | User id | Created | Purpose |
|---|---|---|---|---|
| presentation-qa-release-1797956408@example.test | freelancer | u-0d9575b45a7e | 2026-12-22 | Production release verification (API + Fleet map browser check). Holds 2 test Fleet workflow versions (v2, v3) on its own Fleet only. Identifier confirmed by a successful login and /api/auth/me. |
| presentation-qa-agency-<timestamp>@example.test | agency | not retained | 2026-12-20 | Earlier presentation production QA. Exact email was in a scratch file that was deleted; find by the prefix pattern in the admin user list. |
| presentation-qa-freelancer-<timestamp>@example.test | freelancer | not retained | 2026-12-20 | Same as above. |
| presentation-qa-agency-1798466746@example.test | agency | not retained | 2026-12-28 | Production verification of PR #25 and the mobile API handoff (login, session, read-only endpoints). |
| presentation-qa-freelancer-1798466746@example.test | freelancer | not retained | 2026-12-28 | Same as above. |
| (agency test account for the mobile developer) | agency | not retained | not created yet | Email to be added by the owner when the account is created. |
| (freelancer test account for the mobile developer) | freelancer | not retained | not created yet | Email to be added by the owner when the account is created. |

Passwords are never stored in the repository. Add the two mobile-developer emails here when the owner provides them; delete them when mobile testing ends, and no earlier than the owner decides.
